from collections import deque
from contextlib import ExitStack
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Lock
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from bench.web import make_station_handler
from handoff.desk_web import make_desk_handler
from tests.support import expect, request, run_server, summarize


@dataclass(frozen=True)
class WireRequest:
    method: str
    target: str
    body: bytes | None
    content_type: str | None

    def open(self, desk):
        headers = {'Accept': 'application/json'}
        if self.content_type is not None:
            headers['Content-Type'] = self.content_type
        outbound = Request(desk + self.target, data=self.body, headers=headers, method=self.method)
        try:
            return build_opener(ProxyHandler({})).open(outbound, timeout=4)
        except HTTPError as exc:
            return exc


class DeskRelay:
    def __init__(self, destination):
        self.destination = destination
        self._lock = Lock()
        self._faults = {}
        self._held = deque()

    def arm(self, method, path, mode):
        if mode not in ('hold', 'lose_reply'):
            raise ValueError('unknown transport fault')
        with self._lock:
            self._faults[method, path] = mode

    def take_held(self):
        with self._lock:
            return self._held.popleft()

    def handler(self):
        relay = self

        class RelayHandler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.forward()

            def do_POST(self):
                self.forward()

            def cut(self):
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)

            def forward(self):
                content = self.rfile.read(int(self.headers['Content-Length'])) if self.command == 'POST' else None
                wire = WireRequest(self.command, self.path, content, self.headers.get('Content-Type'))
                with relay._lock:
                    fault = relay._faults.pop((wire.method, urlsplit(wire.target).path), None)
                    if fault == 'hold':
                        relay._held.append(wire)
                if fault == 'hold':
                    self.cut()
                    return
                with wire.open(relay.destination()) as reply:
                    status, payload = reply.code, reply.read()
                    content_type = reply.headers['Content-Type']
                if fault == 'lose_reply' and 200 <= status < 300:
                    self.cut()
                    return
                self.send_response(status)
                self.send_header('Content-Type', content_type)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        return RelayHandler


class BenchPair:
    def __init__(self, station_factories=None):
        self.factories = station_factories or {}

    def __enter__(self):
        with ExitStack() as starting:
            self.root = Path(starting.enter_context(TemporaryDirectory()))
            self.servers = {name: starting.enter_context(ExitStack()) for name in ('desk', 'old', 'next')}
            self.links = {name: DeskRelay(lambda: self.urls['desk']) for name in ('old', 'next')}
            self.relays = {name: starting.enter_context(run_server(link.handler()))
                           for name, link in self.links.items()}
            self.urls = {}
            for name in self.servers:
                self.reopen(name)
            self.stack = starting.pop_all()
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    def stop(self, name):
        self.servers[name].close()
        self.urls.pop(name, None)

    def reopen(self, name):
        self.stop(name)
        db = self.root / f'{name}.sqlite3'
        if name == 'desk':
            handler = make_desk_handler(db)
        else:
            factory = self.factories.get(name, make_station_handler)
            handler = factory(db, self.relays[name])
        self.urls[name] = self.servers[name].enter_context(run_server(handler))

    def api(self, path, *, query=None, body=None, status=200):
        return expect(status, request(self.urls['desk'], path, query=query, body=body, want_json=True))

    def deliver(self, wire, status=200):
        with wire.open(self.urls['desk']) as reply:
            return expect(status, (reply.code, json.load(reply)))

    def html(self, station, path, *, query=None, fields=None, status=200):
        return expect(status, request(self.urls[station], path, query=query, fields=fields))

    def submit(self, station, shown, form_id, *, fields=None, choice=None, status=200):
        control = shown.forms[form_id]
        values = {**control['hidden'], **(fields or {})}
        if choice is not None:
            values[control['buttons'][choice]] = choice
        return self.html(station, control['action'], fields=values, status=status)


def check_v1_transport():
    scope = {'class_id': 'saturday', 'sheet_id': 'A'}
    with BenchPair() as day:
        day.api('/seed', body={'sample': 'class'})
        original = day.html('old', '/issue', fields={**scope, 'width': 40}).nodes['issued']['data-issue']
        query = {'class_id': scope['class_id'], 'issue_id': original, 'side': 'back'}
        first_view = day.html('old', '/view', query=query)
        assert first_view.positions('blue') == (12, 28)
        pending = day.submit('old', first_view, 'action-blue', choice='pin')
        day.links['old'].arm('POST', '/handoff', 'hold')
        unsent = day.submit('old', pending, 'handoff', status=503)
        wire = day.links['old'].take_held()
        before = day.api('/formal', query=scope)
        assert before['colors']['blue']['mode'] == 'unhandled'
        day.api('/publish', body={'class_id': scope['class_id'], 'revision_id': 'r2', 'red': 10, 'blue': 15})
        other = day.html('next', '/issue', fields={**scope, 'width': 40}).nodes['issued']['data-issue']
        fresh = day.html('next', '/view', query={**query, 'issue_id': other})
        assert fresh.positions('blue') == (15, 25) and fresh.nodes['sample']['data-pending'] == '0'

        day.links['old'].arm('POST', '/handoff', 'lose_reply')
        uncertain = day.submit('old', unsent, 'handoff', status=503)
        assert uncertain.nodes['sample']['data-pending'] == '1'
        batch_id = json.loads(wire.body)['batch_id']
        receipt = day.api('/receipt', query={'batch_id': batch_id})
        day.reopen('desk')
        day.reopen('old')
        assert day.deliver(wire) == receipt
        pending = day.html('old', '/view', query=query)
        returned = day.submit('old', pending, 'handoff')
        assert returned.nodes['receipt']['data-receipt'] == receipt['receipt_id']
        finished = day.submit('old', returned, 'action-red', choice='follow')
        day.submit('old', finished, 'handoff')
        proof = day.api('/seal', body=scope)
        readback = day.api('/read', query={'proof_id': proof['proof_id']})
        assert summarize(readback) == {'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}
        print(json.dumps({'first_receipt': receipt['receipt_id'], 'proof': summarize(readback)}, ensure_ascii=False))


def _view(day, station, issue, side=None):
    query = {'class_id': 'saturday', 'issue_id': issue}
    if side is not None:
        query['side'] = side
    return day.html(station, '/view', query=query)


def _pending_rows(page):
    return [(int(key.split('-')[1]), row.get('data-color'), row.get('data-kind'))
            for key, row in page.nodes.items() if key.startswith('pending-')]


def check_transfer_arrivals():
    """The two arrival orders for a paper handed over while its first batch is uncertain."""
    report = {}
    for intake_first in (True, False):
        with BenchPair() as day:
            scope = {'class_id': 'saturday', 'sheet_id': 'A'}
            day.api('/seed', body={'sample': 'class'})
            issue = day.html('old', '/issue', fields={**scope, 'width': 40}).nodes['issued']['data-issue']
            back = _view(day, 'old', issue, 'back')
            first = day.submit('old', back, 'action-blue', choice='pin')
            day.links['old'].arm('POST', '/handoff', 'hold')
            day.submit('old', first, 'handoff', status=503)
            wire = day.links['old'].take_held()
            receipt = day.deliver(wire) if intake_first else None
            day.submit('old', day.submit('old', first, 'turn'), 'action-blue', choice='pin')
            day.api('/publish', body={'class_id': 'saturday', 'revision_id': 'r2', 'red': 10, 'blue': 15})
            day.links['old'].arm('POST', '/transfer', 'hold')
            day.html('old', '/transfer', fields={**scope, 'issue_id': issue, 'from_station': 'old',
                                                 'to_station': 'next', 'side': 'back'}, status=503)
            record = day.deliver(day.links['old'].take_held())
            if intake_first:
                fresh = day.submit('old', _view(day, 'old', issue), 'handoff')
                assert fresh.nodes['receipt']['data-receipt'] == receipt['receipt_id']
            else:
                day.deliver(wire, status=400)
                day.api('/receipt', query={'batch_id': json.loads(wire.body)['batch_id']}, status=404)
            day.stop('old')
            day.reopen('desk')
            day.reopen('next')
            taken = day.html('next', '/takeover', query={'transfer_id': record['transfer_id']})
            assert taken.nodes['takeover']['data-issue'] == issue
            shown = _view(day, 'next', issue)
            assert _pending_rows(shown) == ([(2, 'blue', 'pin')] if intake_first
                                            else [(1, 'blue', 'pin'), (2, 'blue', 'pin')])
            assert shown.positions('blue') == (12, 28)
            assert (day.api('/formal', query=scope)['colors']['blue']['mode']
                    == ('pin' if intake_first else 'unhandled'))
            accepted = day.submit('next', day.submit('next', shown, 'action-red', choice='follow'), 'handoff')
            proof = day.api('/seal', body=scope)
            readback = summarize(day.api('/read', query={'proof_id': proof['proof_id']}))
            assert readback == {'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}
            assert day.api('/transfer', query={'transfer_id': record['transfer_id']}) == record
            report[intake_first] = {'transfer': record['transfer_id'],
                                    'first_receipt': (receipt or {}).get('receipt_id'),
                                    'pending': _pending_rows(shown), 'proof': readback}
    return report


def check_lost_transfer_reply():
    """The hand-off reply is lost and the giving station is stopped; the desk still holds the record."""
    with BenchPair() as day:
        scope = {'class_id': 'saturday', 'sheet_id': 'A'}
        day.api('/seed', body={'sample': 'class'})
        issue = day.html('old', '/issue', fields={**scope, 'width': 40}).nodes['issued']['data-issue']
        day.submit('old', _view(day, 'old', issue, 'back'), 'action-blue', choice='pin')
        day.api('/publish', body={'class_id': 'saturday', 'revision_id': 'r2', 'red': 10, 'blue': 15})
        day.links['old'].arm('POST', '/transfer', 'lose_reply')
        day.html('old', '/transfer', fields={**scope, 'issue_id': issue, 'from_station': 'old',
                                             'to_station': 'next', 'side': 'back'}, status=503)
        record = day.api('/transfer', query={'transfer_id': 'transfer-1'})
        day.stop('old')
        day.reopen('desk')
        day.reopen('next')
        taken = day.html('next', '/takeover', query={'transfer_id': record['transfer_id']})
        assert taken.nodes['takeover']['data-issue'] == issue
        shown = _view(day, 'next', issue)
        assert shown.nodes['sample']['data-pending'] == '1' and shown.positions('blue') == (12, 28)
        accepted = day.submit('next', day.submit('next', shown, 'action-red', choice='follow'), 'handoff')
        proof = day.api('/seal', body=scope)
        readback = summarize(day.api('/read', query={'proof_id': proof['proof_id']}))
        assert readback == {'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}
        day.html('next', '/takeover', query={'transfer_id': record['transfer_id']})
        return {'transfer': record['transfer_id'], 'proof': readback}


if __name__ == '__main__':
    check_v1_transport()
    print(json.dumps(check_transfer_arrivals(), ensure_ascii=False))
    print(json.dumps(check_lost_transfer_reply(), ensure_ascii=False))

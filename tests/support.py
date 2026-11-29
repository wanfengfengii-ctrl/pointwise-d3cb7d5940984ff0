from contextlib import ExitStack, contextmanager
from copy import deepcopy
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener
import unittest

from bench.web import make_station_handler
from handoff.desk_web import make_desk_handler


class Page(HTMLParser):
    def __init__(self, text):
        super().__init__()
        self.text = text
        self.nodes = {}
        self.forms = {}
        self.active = None
        self.feed(text)

    def handle_starttag(self, tag, attributes):
        fields = dict(attributes)
        key = fields.get('id')
        if key:
            self.nodes[key] = fields
        if tag == 'form' and key:
            self.active = {'action': fields['action'], 'hidden': {}, 'buttons': {}}
            self.forms[key] = self.active
        if self.active is None:
            return
        if tag == 'input' and fields.get('type') == 'hidden':
            self.active['hidden'][fields['name']] = fields['value']
        if tag == 'button' and 'name' in fields:
            self.active['buttons'][fields['value']] = fields['name']

    def handle_endtag(self, tag):
        if tag == 'form':
            self.active = None

    def positions(self, color, panel='working'):
        row = self.nodes[f'{panel}-{color}']
        paper, view = row['data-paper-mm'], row['data-view-mm']
        return (int(paper) if paper else None, int(view) if view else None)

    def result(self, panel='formal'):
        return {color: [self.nodes[f'{panel}-{color}']['data-mode'], self.positions(color, panel)[0],
                        self.nodes[f'{panel}-{color}']['data-source'] or None] for color in ('red', 'blue')}


def request(base, path, *, query=None, fields=None, body=None, want_json=False):
    headers = {'Accept': 'application/json' if want_json else 'text/html'}
    url = base + path
    if query is not None:
        url += '?' + urlencode(query)
    data = None
    if fields is not None:
        data = urlencode(fields).encode('utf-8')
        headers['Content-Type'] = 'application/x-www-form-urlencoded'
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode('utf-8')
        headers['Content-Type'] = 'application/json'
    wire = Request(url, data=data, headers=headers)
    try:
        response = build_opener(ProxyHandler({})).open(wire, timeout=6)
    except HTTPError as exc:
        response = exc
    with response:
        text = response.read().decode('utf-8')
        result = json.loads(text) if want_json else Page(text)
        return response.code, result


def expect(status, response):
    actual, result = response
    if actual != status:
        content = result.text if isinstance(result, Page) else result
        raise AssertionError(f'HTTP {actual}, expected {status}: {content}')
    return result


@contextmanager
def run_server(handler):
    class QuietHandler(handler):
        def log_message(self, format, *args):
            pass

    with ThreadingHTTPServer(('127.0.0.1', 0), QuietHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        thread.start()
        try:
            yield f'http://127.0.0.1:{server.server_address[1]}'
        finally:
            server.shutdown()
            thread.join()


class DeskLink:
    def __init__(self, desk):
        self.desk = desk
        self.online = Event()
        self.online.set()
        self._sent = []
        self._lock = Lock()
        self.drop_reply = Event()

    def disconnect(self):
        self.online.clear()

    def reconnect(self):
        self.online.set()

    def last_batch(self):
        with self._lock:
            return deepcopy(self._sent[-1])

    def handler(self):
        link = self

        class Relay(BaseHTTPRequestHandler):
            def do_GET(self):
                self.forward()

            def do_POST(self):
                self.forward()

            def cut(self):
                self.close_connection = True
                self.connection.shutdown(socket.SHUT_RDWR)

            def forward(self):
                data = None
                headers = {'Accept': 'application/json'}
                if self.command == 'POST':
                    data = self.rfile.read(int(self.headers['Content-Length']))
                    headers['Content-Type'] = self.headers['Content-Type']
                if self.path == '/handoff':
                    with link._lock:
                        link._sent.append(json.loads(data))
                if not link.online.is_set():
                    self.cut()
                    return
                incoming = Request(link.desk + self.path, data=data, headers=headers, method=self.command)
                try:
                    response = build_opener(ProxyHandler({})).open(incoming, timeout=4)
                except HTTPError as exc:
                    response = exc
                with response:
                    payload = response.read()
                    if self.path == '/handoff' and link.drop_reply.is_set():
                        link.drop_reply.clear()
                        self.cut()
                        return
                    self.send_response(response.code)
                    self.send_header('Content-Type', response.headers['Content-Type'])
                    self.send_header('Content-Length', str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)

        return Relay


class Workday:
    def __enter__(self):
        with ExitStack() as start:
            root = Path(start.enter_context(TemporaryDirectory()))
            self.desk = start.enter_context(run_server(make_desk_handler(root / 'desk.sqlite3')))
            self.link = DeskLink(self.desk)
            self.relay = start.enter_context(run_server(self.link.handler()))
            self.station_db = root / 'station.sqlite3'
            self.station_server = start.enter_context(ExitStack())
            self.restart_station()
            self.stack = start.pop_all()
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    def restart_station(self):
        self.station_server.close()
        self.station = self.station_server.enter_context(
            run_server(make_station_handler(self.station_db, self.relay, 'old')))

    def api(self, path, *, query=None, body=None, status=200):
        return expect(status, request(self.desk, path, query=query, body=body, want_json=True))

    def seed(self, sample='class'):
        return self.api('/seed', body={'sample': sample})

    def publish(self, revision_id, red, blue, *, class_id='saturday', status=200, path='/publish'):
        return self.api(path, body={'class_id': class_id, 'revision_id': revision_id, 'red': red, 'blue': blue},
                        status=status)

    def issue(self, sheet, *, class_id='saturday', width=40, status=200):
        result = expect(status, request(self.station, '/issue', fields={
            'class_id': class_id, 'sheet_id': sheet, 'width': width,
        }))
        return result.nodes['issued']['data-issue'] if status == 200 else result

    def view(self, issue, *, class_id='saturday', side=None, status=200):
        fields = {'class_id': class_id, 'issue_id': issue}
        if side is not None:
            fields['side'] = side
        return expect(status, request(self.station, '/view', query=fields))

    def submit(self, showed, form_id, *, value=None, status=200):
        control = showed.forms[form_id]
        fields = dict(control['hidden'])
        if value is not None:
            fields[control['buttons'][value]] = value
        return expect(status, request(self.station, control['action'], fields=fields))

    def action(self, showed, color, kind, *, status=200):
        return self.submit(showed, f'action-{color}', value=kind, status=status)

    def formal(self, sheet, class_id='saturday'):
        return self.api('/formal', query={'class_id': class_id, 'sheet_id': sheet})

    def seal(self, sheet, class_id='saturday', status=200):
        return self.api('/seal', body={'class_id': class_id, 'sheet_id': sheet}, status=status)

    def read(self, proof_id, status=200):
        return self.api('/read', query={'proof_id': proof_id}, status=status)


class WebTest(unittest.TestCase):
    def setUp(self):
        self.day = self.enterContext(Workday())
        self.day.seed()


def summarize(proof):
    return {line['color']: [line['mode'], line['paper_mm'], line['source_revision']]
            for line in proof['lines']}


def complete(day, issue, blue_kind='pin', *, class_id='saturday'):
    showed = day.view(issue, class_id=class_id)
    showed = day.action(showed, 'blue', blue_kind)
    showed = day.action(showed, 'red', 'follow')
    return day.submit(showed, 'handoff')


def demo():
    path = Path(__file__).resolve().parents[1] / 'samples' / 'workday.json'
    scene = json.loads(path.read_text(encoding='utf-8'))
    class_id = scene['class_id']
    a, b = scene['sheets']
    with Workday() as day:
        day.seed()
        issues = {sheet: day.issue(sheet, class_id=class_id, width=scene['width']) for sheet in (a, b)}
        initial = day.api('/current', query={'class_id': class_id})
        day.link.disconnect()
        pages = {}
        backs = {}
        for sheet, kind in ((a, 'pin'), (b, 'follow')):
            back = day.view(issues[sheet], class_id=class_id, side='back')
            backs[sheet] = list(back.positions('blue'))
            acted = day.action(back, 'blue', kind)
            front = day.submit(acted, 'turn')
            pages[sheet] = day.action(front, 'red', 'follow')
        day.publish(class_id=class_id, **scene['publication'])
        day.link.reconnect()
        accepted = {sheet: day.submit(pages[sheet], 'handoff').result() for sheet in (a, b)}
        sealed = {sheet: day.seal(sheet, class_id) for sheet in (a, b)}
        readback = {sheet: summarize(day.read(proof['proof_id'])) for sheet, proof in sealed.items()}
        expected_backs = {a: [12, 28], b: [12, 28]}
        if (initial['revision_id'] != scene['initial_revision'] or backs != expected_backs
                or accepted != scene['expected'] or readback != scene['expected']):
            raise AssertionError(f'当班校样偏差：{backs!r} {accepted!r} {readback!r}')
        report = {
            'case_id': 'v5.equal_value_two_sheets',
            'input': {'initial_positions': initial['positions'], 'workday': scene['publication'],
                      'width_mm': scene['width'], 'choices': {a: 'pin', b: 'follow'}},
            'expected': {'back_positions': expected_backs, 'formal': scene['expected']},
            'actual': {'back_positions': backs, 'formal': accepted},
            'downstream_expected': scene['expected'], 'downstream_actual': readback,
            'code_paths': ['paper/sides.py', 'bench/actions.py', 'handoff/reconcile.py', 'proof/seal.py'],
            'oracle': '手算 40−12＝28。固定蓝版沿旧稿 12 mm，跟版蓝版用新稿 15 mm，两张纸的红版均用新稿 10 mm。',
        }
        print('POINTWISE_SCENARIO ' + json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    demo()

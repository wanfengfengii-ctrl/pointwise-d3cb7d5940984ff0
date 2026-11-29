import json
import unittest

from transfer_fixture import BenchPair

SCOPE = {'class_id': 'saturday', 'sheet_id': 'A'}


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.day = self.enterContext(BenchPair())
        self.day.api('/seed', body={'sample': 'class'})

    def _issue(self, station='old'):
        return self.day.html(station, '/issue', fields={**SCOPE, 'width': 40}).nodes['issued']['data-issue']

    def _first_pin(self, issue, station='old'):
        back = self.day.html(station, '/view', query={**SCOPE, 'issue_id': issue, 'side': 'back'})
        return self.day.submit(station, back, 'action-blue', choice='pin')

    def _transfer(self, issue, *, to_station='next', side='back', status=200):
        return self.day.html('old', '/transfer', fields={
            **SCOPE, 'issue_id': issue, 'from_station': 'old', 'to_station': to_station, 'side': side,
        }, status=status)

    def _take_over(self, transfer_id, station='next', status=200):
        return self.day.html(station, '/takeover', query={'transfer_id': transfer_id}, status=status)

    def test_old_batch_arriving_first_keeps_receipt_and_deducts_pending(self):
        day = self.day
        issue = self._issue()
        first = self._first_pin(issue)
        day.links['old'].arm('POST', '/handoff', 'hold')
        day.submit('old', first, 'handoff', status=503)
        wire = day.links['old'].take_held()
        receipt = day.deliver(wire)
        second = day.submit('old', day.submit('old', first, 'turn'), 'action-blue', choice='pin')
        day.api('/publish', body={'class_id': 'saturday', 'revision_id': 'r2', 'red': 10, 'blue': 15})
        transfer = self._transfer(issue).nodes['transfer']['data-transfer']
        fresh = day.submit('old', day.html('old', '/view', query={**SCOPE, 'issue_id': issue}), 'handoff')
        self.assertEqual(receipt['receipt_id'], fresh.nodes['receipt']['data-receipt'])
        day.stop('old')
        day.reopen('desk')
        day.reopen('next')
        taken = self._take_over(transfer)
        self.assertEqual(issue, taken.nodes['takeover']['data-issue'])
        shown = day.html('next', '/view', query={**SCOPE, 'issue_id': issue})
        self.assertEqual('1', shown.nodes['sample']['data-pending'])
        self.assertEqual('back', shown.nodes['sample']['data-side'])
        self.assertEqual((12, 28), shown.positions('blue'))
        self.assertEqual('pin', day.api('/formal', query=SCOPE)['colors']['blue']['mode'])
        rows = [row for row in self._pending_rows(shown)]
        self.assertEqual([(2, 'blue', 'pin')], rows)

    def test_late_old_batch_after_transfer_is_rejected(self):
        day = self.day
        issue = self._issue()
        first = self._first_pin(issue)
        day.links['old'].arm('POST', '/handoff', 'hold')
        day.submit('old', first, 'handoff', status=503)
        wire = day.links['old'].take_held()
        day.submit('old', day.submit('old', first, 'turn'), 'action-blue', choice='pin')
        day.api('/publish', body={'class_id': 'saturday', 'revision_id': 'r2', 'red': 10, 'blue': 15})
        transfer = self._transfer(issue).nodes['transfer']['data-transfer']
        with self.assertRaises(AssertionError) as caught:
            day.deliver(wire)
        self.assertIn('HTTP 400', str(caught.exception))
        day.api('/receipt', query={'batch_id': json.loads(wire.body)['batch_id']}, status=404)
        day.stop('old')
        day.reopen('desk')
        day.reopen('next')
        self._take_over(transfer)
        shown = day.html('next', '/view', query={**SCOPE, 'issue_id': issue})
        self.assertEqual('2', shown.nodes['sample']['data-pending'])
        self.assertEqual([(1, 'blue', 'pin'), (2, 'blue', 'pin')], list(self._pending_rows(shown)))
        self.assertEqual('unhandled', day.api('/formal', query=SCOPE)['colors']['blue']['mode'])
        self.assertEqual('28', shown.nodes['pending-1']['data-view-mm'])
        self.assertEqual('12', shown.nodes['pending-2']['data-view-mm'])
        self.assertEqual('r1', shown.nodes['pending-2']['data-source'])
        self.assertEqual('r1', shown.nodes['pending-2']['data-revision'])
        accepted = day.submit('next', day.submit('next', shown, 'action-red', choice='follow'), 'handoff')
        self.assertEqual({'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}, accepted.result())

    def test_only_named_station_may_take_over_and_only_once(self):
        day = self.day
        issue = self._issue()
        self._first_pin(issue)
        transfer = self._transfer(issue, to_station='next').nodes['transfer']['data-transfer']
        self._transfer(issue, to_station='other', status=400)
        day.html('next', '/takeover', query={'transfer_id': transfer})
        taken = self._take_over(transfer)
        self.assertEqual(transfer, taken.nodes['takeover']['data-transfer'])
        self.assertEqual('next', day.api('/transfer', query={'transfer_id': transfer})['to_station'])

    def test_lost_transfer_reply_recovers_at_desk_with_old_station_down(self):
        day = self.day
        issue = self._issue()
        self._first_pin(issue)
        day.api('/publish', body={'class_id': 'saturday', 'revision_id': 'r2', 'red': 10, 'blue': 15})
        day.links['old'].arm('POST', '/transfer', 'lose_reply')
        uncertain = self._transfer(issue, status=503)
        self.assertEqual('1', self.day.html('old', '/view', query={**SCOPE, 'issue_id': issue})
                         .nodes['sample']['data-pending'])
        record = day.api('/transfer', query={'transfer_id': 'transfer-1'})
        self.assertEqual('next', record['to_station'])
        self.assertEqual(1, len(record['operations']))
        day.stop('old')
        day.reopen('desk')
        day.reopen('next')
        taken = self._take_over('transfer-1')
        self.assertEqual(issue, taken.nodes['takeover']['data-issue'])
        shown = day.html('next', '/view', query={**SCOPE, 'issue_id': issue})
        self.assertEqual('1', shown.nodes['sample']['data-pending'])
        self.assertEqual('back', shown.nodes['sample']['data-side'])
        self.assertEqual((12, 28), shown.positions('blue'))
        accepted = day.submit('next', day.submit('next', shown, 'action-red', choice='follow'), 'handoff')
        self.assertEqual({'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}, accepted.result())
        proof = day.api('/seal', body=SCOPE)
        self.assertEqual({'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']},
                         {line['color']: [line['mode'], line['paper_mm'], line['source_revision']]
                          for line in day.api('/read', query={'proof_id': proof['proof_id']})['lines']})
        day.stop('old')
        again = self._take_over('transfer-1')
        self.assertEqual(issue, again.nodes['takeover']['data-issue'])

    def test_takeover_is_repeatable_and_keeps_original_evidence(self):
        day = self.day
        issue = self._issue()
        self._first_pin(issue)
        day.api('/publish', body={'class_id': 'saturday', 'revision_id': 'r2', 'red': 10, 'blue': 15})
        transfer = self._transfer(issue).nodes['transfer']['data-transfer']
        self._take_over(transfer)
        day.reopen('next')
        self._take_over(transfer)
        shown = day.html('next', '/view', query={**SCOPE, 'issue_id': issue})
        self.assertEqual('1', shown.nodes['sample']['data-pending'])
        self.assertEqual((12, 28), shown.positions('blue'))
        self.assertEqual('r1', shown.nodes['sample']['data-revision'])
        pinned = day.submit('next', shown, 'action-red', choice='follow')
        accepted = day.submit('next', pinned, 'handoff')
        self.assertEqual({'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}, accepted.result())
        self.assertEqual([], list(self._pending_rows(accepted)))

    def test_original_station_cannot_first_return_after_transfer(self):
        day = self.day
        issue = self._issue()
        self._first_pin(issue)
        transfer = self._transfer(issue).nodes['transfer']['data-transfer']
        batch = {
            **SCOPE, 'issue_id': issue, 'batch_id': 'batch-old-direct', 'station': 'old',
            'operations': [{
                'seq': 1, **SCOPE, 'issue_id': issue, 'color': 'blue', 'kind': 'pin', 'paper_mm': 12,
                'view': {'version': 1, 'side': 'back', 'revision_id': 'r1', 'view_mm': 28,
                         'source_revision': 'r1', 'pin_ref': None},
            }],
        }
        day.api('/handoff', body=batch, status=400)
        day.api('/receipt', query={'batch_id': 'batch-old-direct'}, status=404)
        self.assertEqual('unhandled', day.api('/formal', query=SCOPE)['colors']['blue']['mode'])
        spoofed = {**batch, 'batch_id': 'batch-spoofed', 'station': 'next'}
        day.api('/handoff', body=spoofed, status=400)

    def _pending_rows(self, page):
        return [(int(key.split('-')[1]), attributes.get('data-color'), attributes.get('data-kind'))
                for key, attributes in page.nodes.items() if key.startswith('pending-')]

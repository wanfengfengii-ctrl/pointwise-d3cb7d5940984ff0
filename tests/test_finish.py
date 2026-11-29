from tests.support import WebTest, complete, expect, request, summarize


class FinishTests(WebTest):
    def test_missing_color_blocks_seal(self):
        day = self.day
        day.seed('sparse')
        issue = day.issue('C', class_id='first-print')
        page = day.view(issue, class_id='first-print')
        self.assertEqual((None, None), page.positions('red'))
        day.action(page, 'red', 'pin', status=400)
        self.assertEqual('0', day.view(issue, class_id='first-print').nodes['sample']['data-pending'])
        accepted = complete(day, issue, class_id='first-print')
        self.assertEqual(['follow', None, 'blank-red'], accepted.result()['red'])
        pending = day.seal('C', 'first-print', status=409)
        self.assertEqual({'status': 'pending', 'class_id': 'first-print', 'sheet_id': 'C', 'missing': ['red']}, pending)
        day.read('proof-1', status=404)

    def test_zero_is_a_position(self):
        day = self.day
        day.seed('sparse')
        issue = day.issue('C', class_id='first-print')
        complete(day, issue, class_id='first-print')
        day.seal('C', 'first-print', status=409)
        day.publish('zero-red', 0, 13, class_id='first-print')
        proof = day.seal('C', 'first-print')
        self.assertEqual('proof-1', proof['proof_id'])
        self.assertEqual({'red': ['follow', 0, 'zero-red'], 'blue': ['pin', 12, 'blank-red']}, summarize(proof))

    def test_sealed_proof_survives_new_revision(self):
        day = self.day
        issue = day.issue('A')
        complete(day, issue)
        sealed = day.seal('A')
        html_before = expect(200, request(day.desk, '/read', query={'proof_id': sealed['proof_id']})).text
        day.publish('r2', 10, 15)
        self.assertEqual('r2', day.api('/current', query={'class_id': 'saturday'})['revision_id'])
        self.assertEqual(sealed, day.read(sealed['proof_id']))
        html_after = expect(200, request(day.desk, '/read', query={'proof_id': sealed['proof_id']})).text
        self.assertEqual(html_before, html_after)
        self.assertIn('8 mm', html_after)
        self.assertEqual(10, day.formal('A')['colors']['red']['paper_mm'])

    def test_frozen_provenance_and_unknown_number(self):
        day = self.day
        issue = day.issue('A')
        pending = day.view(issue, side='back')
        pending = day.action(pending, 'blue', 'pin')
        pending = day.action(day.submit(pending, 'turn'), 'red', 'follow')
        day.publish('r2', 10, 15)
        day.submit(pending, 'handoff')
        old = day.seal('A')
        day.publish('r3', 11, 20)
        read = day.read(old['proof_id'])
        self.assertEqual('r2', read['sealed_revision'])
        self.assertEqual({'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}, summarize(read))
        lines = {line['color']: line for line in read['lines']}
        self.assertEqual(('back', 28), (lines['blue']['evidence']['side'], lines['blue']['evidence']['view_mm']))
        self.assertEqual('r3', day.formal('A')['revision']['revision_id'])
        error = day.read('proof-999', status=404)
        self.assertIn('找不到', error['error'])

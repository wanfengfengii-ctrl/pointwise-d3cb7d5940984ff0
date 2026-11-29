from copy import deepcopy

from tests.support import WebTest, complete, summarize


class ReviewTests(WebTest):
    def test_reverse_view_preserves_paper_position(self):
        day = self.day
        issue = day.issue('A')
        face = day.view(issue)
        back = day.submit(face, 'turn')
        returned = day.submit(back, 'turn')
        self.assertEqual((12, 12), face.positions('blue'))
        self.assertEqual((12, 28), back.positions('blue'))
        self.assertEqual((12, 12), returned.positions('blue'))
        self.assertEqual('back', back.nodes['sample']['data-side'])
        self.assertEqual('0', returned.nodes['sample']['data-pending'])
        day.action(face, 'blue', 'pin', status=400)
        self.assertEqual('0', day.view(issue).nodes['sample']['data-pending'])

    def test_equal_pin_and_follow_after_publication(self):
        day = self.day
        issue = day.issue('A')
        day.link.disconnect()
        showed = day.view(issue)
        fixed = day.action(showed, 'blue', 'pin')
        pending = day.action(fixed, 'red', 'follow')
        self.assertEqual({'red': ['follow', 8, 'r1'], 'blue': ['pin', 12, 'r1']}, pending.result('working'))
        day.publish('r2', 10, 15)
        day.link.reconnect()
        accepted = day.submit(pending, 'handoff')
        expected = {'red': ['follow', 10, 'r2'], 'blue': ['pin', 12, 'r1']}
        self.assertEqual(expected, accepted.result())
        self.assertEqual(expected, summarize(day.seal('A')))

    def test_equal_value_two_sheets(self):
        day = self.day
        a, b = day.issue('A'), day.issue('B')
        day.link.disconnect()
        a_page = day.view(a, side='back')
        b_page = day.view(b, side='back')
        self.assertEqual((12, 28), a_page.positions('blue'))
        self.assertEqual((12, 28), b_page.positions('blue'))
        pages = [day.action(a_page, 'blue', 'pin'), day.action(b_page, 'blue', 'follow')]
        pages = [day.action(day.submit(page, 'turn'), 'red', 'follow') for page in pages]
        day.publish('r2', 10, 15)
        day.link.reconnect()
        for sheet, page, blue in zip(('A', 'B'), pages, (['pin', 12, 'r1'], ['follow', 15, 'r2'])):
            with self.subTest(sheet=sheet):
                expected = {'red': ['follow', 10, 'r2'], 'blue': blue}
                self.assertEqual(expected, day.submit(page, 'handoff').result())
                self.assertEqual(expected, summarize(day.seal(sheet)))

    def test_reverse_then_front_keeps_original_view(self):
        day = self.day
        issue = day.issue('A')
        day.link.disconnect()
        back = day.view(issue, side='back')
        self.assertEqual((12, 28), back.positions('blue'))
        pinned = day.action(back, 'blue', 'pin')
        front = day.submit(pinned, 'turn')
        self.assertEqual((12, 12), front.positions('blue'))
        pending = day.action(front, 'red', 'follow')
        day.publish('r2', 10, 15)
        day.link.reconnect()
        accepted = day.submit(pending, 'handoff')
        evidence = day.formal('A')['colors']['blue']['evidence']
        self.assertEqual(('back', 28, 'r1'), (evidence['side'], evidence['view_mm'], evidence['revision_id']))
        expected = {'blue': ['pin', 12, 'r1'], 'red': ['follow', 10, 'r2']}
        self.assertEqual(expected, accepted.result())
        self.assertEqual(expected, summarize(day.seal('A')))

    def test_color_order_survives_reopening_station(self):
        day = self.day
        issue = day.issue('A')
        day.link.disconnect()
        page = day.action(day.view(issue), 'blue', 'pin')
        page = day.action(page, 'blue', 'follow')
        day.action(page, 'red', 'pin')
        day.restart_station()
        pending = day.view(issue)
        self.assertEqual('3', pending.nodes['sample']['data-pending'])
        day.publish('r2', 10, 15)
        day.link.reconnect()
        accepted = day.submit(pending, 'handoff')
        operations = day.link.last_batch()['operations']
        self.assertEqual([(1, 'blue', 'pin'), (2, 'blue', 'follow'), (3, 'red', 'pin')],
                         [(o['seq'], o['color'], o['kind']) for o in operations])
        expected = {'red': ['pin', 8, 'r1'], 'blue': ['follow', 15, 'r2']}
        self.assertEqual(expected, accepted.result())
        self.assertEqual(expected, summarize(day.seal('A')))

    def test_unresolved_view_rejects_whole_batch(self):
        day = self.day
        issue = day.issue('A')
        committed = complete(day, issue)
        pending = day.action(day.action(committed, 'blue', 'follow'), 'red', 'pin')
        before = day.formal('A')
        day.link.disconnect()
        returned = day.submit(pending, 'handoff', status=503)
        self.assertEqual('2', returned.nodes['sample']['data-pending'])
        batch = day.link.last_batch()
        for label, mutate in (
                ('view', lambda operation: operation['view'].pop('side')),
                ('color', lambda operation: operation.update(color='green')),
                ('identity', lambda operation: operation.update(sheet_id='B'))):
            with self.subTest(missing=label):
                invalid = deepcopy(batch)
                mutate(invalid['operations'][1])
                day.api('/handoff', body=invalid, status=400)
                self.assertEqual(before, day.formal('A'))
                day.api('/receipt', query={'batch_id': batch['batch_id']}, status=404)
        day.link.reconnect()
        accepted = day.submit(returned, 'handoff')
        self.assertEqual({'red': ['pin', 8, 'r1'], 'blue': ['follow', 12, 'r1']}, accepted.result())
        self.assertEqual(batch, day.link.last_batch())

    def test_repeat_handoff_returns_first_receipt(self):
        day = self.day
        issue = day.issue('A')
        page = day.action(day.view(issue), 'blue', 'pin')
        page = day.action(page, 'red', 'follow')
        day.link.drop_reply.set()
        waiting = day.submit(page, 'handoff', status=503)
        self.assertEqual('2', waiting.nodes['sample']['data-pending'])
        batch = day.link.last_batch()
        receipt = day.api('/receipt', query={'batch_id': batch['batch_id']})
        day.publish('r2', 10, 15)
        day.restart_station()
        resent = day.submit(day.view(issue), 'handoff')
        self.assertEqual(batch, day.link.last_batch())
        self.assertEqual(receipt['receipt_id'], resent.nodes['receipt']['data-receipt'])
        self.assertEqual('0', resent.nodes['sample']['data-pending'])
        self.assertEqual(8, resent.positions('red', 'formal')[0])
        refreshed = day.submit(resent, 'refresh')
        self.assertEqual(10, refreshed.positions('red', 'formal')[0])
        self.assertEqual(receipt, day.api('/handoff', body=batch))

    def test_replay_after_other_batch_does_not_restore_old_binding(self):
        day = self.day
        issue = day.issue('A')
        first_page = complete(day, issue)
        first_batch = day.link.last_batch()
        first = day.api('/receipt', query={'batch_id': first_batch['batch_id']})
        day.publish('r2', 10, 15)
        second_page = day.submit(day.action(first_page, 'blue', 'follow'), 'handoff')
        self.assertNotEqual(first['receipt_id'], second_page.nodes['receipt']['data-receipt'])
        self.assertEqual(['follow', 15, 'r2'], second_page.result()['blue'])
        before = day.formal('A')
        self.assertEqual(first, day.api('/handoff', body=first_batch))
        different = deepcopy(first_batch)
        different['operations'][0]['paper_mm'] = 11
        day.api('/handoff', body=different, status=400)
        self.assertEqual(before, day.formal('A'))
        self.assertEqual(['follow', 15, 'r2'], summarize(day.seal('A'))['blue'])

    def test_new_actions_after_uncertain_delivery_keep_original_reference(self):
        day = self.day
        issue = day.issue('A')
        pending = day.action(day.view(issue), 'blue', 'pin')
        day.link.drop_reply.set()
        uncertain = day.submit(pending, 'handoff', status=503)
        first_batch = day.link.last_batch()
        second_pin = day.action(day.submit(uncertain, 'turn'), 'blue', 'pin')
        day.publish('r2', 10, 15)
        partial = day.submit(second_pin, 'handoff')
        self.assertEqual(first_batch, day.link.last_batch())
        self.assertEqual('1', partial.nodes['sample']['data-pending'])
        final = day.submit(partial, 'handoff')
        self.assertEqual(['pin', 12, 'r1'], final.result()['blue'])
        again = day.submit(day.action(final, 'blue', 'pin'), 'handoff')
        self.assertEqual(['pin', 12, 'r1'], again.result()['blue'])
        self.assertEqual('receipt', day.link.last_batch()['operations'][0]['view']['pin_ref']['kind'])

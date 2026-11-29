from tests.support import WebTest, complete, expect, request


class PrepareTests(WebTest):
    def test_seed_preserves_published_revision(self):
        day = self.day
        day.publish('r2', 10, 15)
        installed = day.seed()
        self.assertEqual('r2', installed['current_revision'])
        self.assertEqual([('A', 40), ('B', 40)], [(row['sheet_id'], row['width']) for row in installed['sheets']])
        self.assertEqual('r2', day.view(day.issue('B')).nodes['sample']['data-revision'])
        self.assertEqual({'red': 8, 'blue': 12},
                         day.api('/revision', query={'class_id': 'saturday', 'revision_id': 'r1'})['positions'])

    def test_seed_preserves_completed_records(self):
        day = self.day
        day.publish('r2', 10, 15)
        issue = day.issue('A')
        complete(day, issue)
        batch = day.link.last_batch()
        receipt = day.api('/receipt', query={'batch_id': batch['batch_id']})
        proof = day.seal('A')
        day.seed()
        material = day.api('/issue', query={'class_id': 'saturday', 'issue_id': issue})
        self.assertEqual((issue, 'A', 'r2'), (material['issue_id'], material['sheet_id'], material['revision_id']))
        self.assertEqual(receipt, day.api('/receipt', query={'batch_id': batch['batch_id']}))
        self.assertEqual(proof, day.read(proof['proof_id']))
        self.assertEqual('r2', day.api('/current', query={'class_id': 'saturday'})['revision_id'])

    def test_out_of_bounds_revision(self):
        day = self.day
        day.publish('near-edge', 0, 40)
        rejected = day.publish('too-wide', 0, 41, status=400)
        self.assertIn('blue', rejected['error'])
        self.assertEqual('near-edge', day.api('/current', query={'class_id': 'saturday'})['revision_id'])
        day.api('/revision', query={'class_id': 'saturday', 'revision_id': 'too-wide'}, status=404)
        page = day.view(day.issue('A'))
        self.assertEqual((40, 40), page.positions('blue'))

    def test_publish_valid_edges_and_preview_deltas(self):
        day = self.day
        preview = day.publish('edges', 0, 40, path='/preview')
        self.assertEqual({'red': -8, 'blue': 28}, preview['differences'])
        self.assertEqual('r1', day.api('/current', query={'class_id': 'saturday'})['revision_id'])
        html = expect(200, request(day.desk, '/preview', fields={
            'class_id': 'saturday', 'revision_id': 'edges', 'red': 0, 'blue': 40,
        }))
        self.assertIn('-8 mm', html.text)
        self.assertIn('+28 mm', html.text)
        result = day.publish('edges', 0, 40)
        self.assertEqual({'red': 0, 'blue': 40}, result['draft']['positions'])
        self.assertEqual({'red': None, 'blue': -40},
                         day.publish('blank', None, 0, path='/preview')['differences'])

    def test_wrong_class_cannot_open(self):
        day = self.day
        day.seed('sparse')
        day.api('/register', body={'class_id': 'first-print', 'sheet_id': 'A', 'width': 40})
        a = day.issue('A')
        other_a = day.issue('A', class_id='first-print')
        day.issue('B', class_id='first-print', status=404)
        day.issue('A', width=39, status=400)
        day.link.disconnect()
        wrong = day.view(a, class_id='first-print', status=400)
        self.assertNotIn('action-blue', wrong.forms)
        self.assertIn('班次不符', wrong.text)
        right = day.view(a)
        another = day.view(other_a, class_id='first-print')
        self.assertEqual('0', right.nodes['sample']['data-pending'])
        self.assertEqual('0', another.nodes['sample']['data-pending'])
        self.assertEqual((8, 8), right.positions('red'))
        self.assertEqual((None, None), another.positions('red'))

    def test_valid_issue_opens_offline_in_linked_revision(self):
        day = self.day
        a = day.issue('A')
        day.link.disconnect()
        day.publish('r2', 10, 15)
        page = day.view(a)
        self.assertEqual('r1', page.nodes['sample']['data-revision'])
        self.assertEqual((12, 12), page.positions('blue'))
        day.submit(page, 'refresh', status=503)
        self.assertEqual((12, 12), day.view(a).positions('blue'))

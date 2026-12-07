from tests.support import HttpCase, scenario


class TransferTests(HttpCase):
    def setUp(self):
        super().setUp()
        self.lab.assignment()

    def move_request(self, targets, number='M01', destination='west'):
        return dict(visit='T01', number=number, origin_order='W01', destination=destination, targets=targets)

    def states(self, response):
        return {(row['member'], row['project']): row['state'] for row in response['outcomes']}

    def test_completed_item_stays_at_origin(self):
        receipt = self.lab.delivery('east', 'T01', 'W01', '甲', 'touch', 'E01')
        request = self.move_request([['甲', 'touch'], ['甲', 'oral']])
        moved = self.lab.visit('/move', request)
        retained = next(row for row in moved['outcomes'] if row['project'] == 'touch')
        self.assertEqual(retained['state'], 'retained')
        self.assertEqual(retained['receipt'], receipt)
        self.assertEqual(len(moved['ready']), 1)
        grant = moved['ready'][0]
        self.assertEqual((grant['member'], grant['project']), ('甲', 'oral'))
        denied = self.rejects(409, 'no_first_delivery_right', self.lab.delivery,
                              'west', 'T01', grant['order'], '甲', 'touch', 'W90')
        self.assertEqual(self.lab.station('west', '/receipts', {'visit': 'T01'}), [])
        scenario('V4', request, receipt, retained['receipt'], 'no_first_delivery_right', denied['error'],
                 ['station/release.py', 'transfer/handover.py', 'station/delivery.py'],
                 '实做先提交，目标中只有另一项可以交出')

    def test_partial_move_and_late_order(self):
        delayed = self.lab.queue_delivery('east', 'T01', 'W01', '乙', 'touch', 'E02')
        request = self.move_request([['甲', 'oral'], ['乙', 'touch']])
        moved = self.lab.visit('/move', request)
        grants = {(entry['member'], entry['project']): entry for entry in moved['ready']}
        self.assertEqual(set(grants), {('甲', 'oral'), ('乙', 'touch')})
        self.assertEqual(len(moved['ready']), 2)
        west = self.lab.delivery('west', 'T01', grants['乙', 'touch']['order'], '乙', 'touch', 'W02')
        rejection = self.rejects(409, 'no_first_delivery_right', delayed)
        loaded = self.lab.visit('/load', {'visit': 'T01', 'station': 'east', 'order': 'W01'})
        self.assertEqual(loaded['items'], [['甲', 'touch'], ['乙', 'oral']])
        east = self.lab.delivery('east', 'T01', 'W01', '乙', 'oral', 'E03')
        for member, project in [('甲', 'touch'), ('乙', 'oral')]:
            self.rejects(409, 'no_first_delivery_right', self.lab.delivery,
                         'west', 'T01', grants['乙', 'touch']['order'], member, project, 'W91')
        actual = [west['station'], east['station'], rejection['error']]
        self.assertEqual(actual, ['west', 'east', 'no_first_delivery_right'])
        self.assertEqual(self.lab.station('east', '/receipts', {'visit': 'T01'}), [east])
        self.assertEqual(self.lab.station('west', '/receipts', {'visit': 'T01'}), [west])
        scenario('V5', request, [['乙', 'touch'], ['甲', 'oral']], [list(key) for key in grants],
                 ['west', 'east', 'no_first_delivery_right'], actual,
                 ['transfer/qualification.py', 'station/release.py', 'station/delivery.py', 'transfer/handover.py'],
                 '只转甲口述和乙触读，乙口述和甲触读仍在同一原单')

    def test_reopen_after_lost_reply(self):
        self.lab.cut('east', '/release_item', member='乙', project='touch')
        request = self.move_request([['甲', 'oral'], ['乙', 'touch']])
        first = self.lab.visit('/move', request)
        self.assertEqual(self.states(first), {('甲', 'oral'): 'received', ('乙', 'touch'): 'pending'})
        self.assertEqual(len(first['ready']), 1)
        progress = self.lab.visit('/progress', {'visit': 'T01'})['items']
        summary = [[row['member'], row['project'], row['state'], row['station']] for row in progress]
        self.assertEqual(summary, [['甲', 'touch', 'ready', 'east'], ['甲', 'oral', 'ready', 'west'],
                                   ['乙', 'touch', 'pending', None], ['乙', 'oral', 'ready', 'east']])
        self.lab.delivery('west', 'T01', first['ready'][0]['order'], '甲', 'oral', 'W01')
        self.lab.delivery('east', 'T01', 'W01', '乙', 'oral', 'E03')
        self.rejects(409, 'no_first_delivery_right', self.lab.delivery, 'east', 'T01', 'W01', '乙', 'touch', 'E02')
        self.lab.reopen()
        recovered = self.lab.visit('/move_status', {'visit': 'T01', 'number': 'M01'})
        same = dict(request, targets=list(reversed(request['targets'])))
        self.assertEqual(self.lab.visit('/move', same), recovered)
        self.rejects(409, 'move_number_conflict', self.lab.visit, '/move', dict(request, targets=[['乙', 'touch']]))
        self.assertEqual(self.lab.visit('/move_status', {'visit': 'T01', 'number': 'M01'}), recovered)
        self.assertIn(first['ready'][0], recovered['ready'])
        after = [row['state'] for row in recovered['outcomes']]
        before = [row['state'] for row in first['outcomes']]
        self.assertEqual(after, ['received', 'received'])
        by_member = {row['member']: row for row in recovered['ready']}
        receipt = self.lab.delivery('west', 'T01', by_member['乙']['order'], '乙', 'touch', 'W02')
        self.assertEqual(receipt['station'], 'west')
        scenario('V6', request, ['pending', 'received'], before,
                 {'states': ['received', 'received'], 'station': 'west'}, {'states': after, 'station': receipt['station']},
                 ['station/release.py', 'transfer/handover.py', 'transfer/status.py', 'station/intake.py'],
                 '乙的交出已提交但未回包，查单恢复后只能在西站做乙触读')

    def test_receiver_commit_reply_lost(self):
        self.lab.cut('west', '/register_handoff_order', member='乙')
        request = self.move_request([['甲', 'oral'], ['乙', 'touch']])
        first = self.lab.visit('/move', request)
        self.assertEqual(self.states(first), {('甲', 'oral'): 'received', ('乙', 'touch'): 'pending'})
        registered = self.lab.station('west', '/executables', {'visit': 'T01'})
        west_order = next(row['order'] for row in registered if row['member'] == '乙')
        self.assertEqual(len(registered), 2)
        self.lab.reopen()
        recovered = self.lab.visit('/move', request)
        grant = next(row for row in recovered['ready'] if row['member'] == '乙')
        self.assertEqual(grant['order'], west_order)
        self.assertEqual(self.lab.station('west', '/executables', {'visit': 'T01'}), registered)

    def test_reject_outside_subset_without_reserving_valid_target(self):
        request = self.move_request([['甲', 'oral'], ['丙', 'touch']])
        self.rejects(422, 'targets_outside_origin_order', self.lab.visit, '/move', request)
        self.rejects(404, 'move_not_found', self.lab.visit, '/move_status', {'visit': 'T01', 'number': 'M01'})
        self.assertEqual(self.lab.station('west', '/executables', {'visit': 'T01'}), [])
        moved = self.lab.visit('/move', dict(request, targets=[['甲', 'oral']]))
        self.assertEqual(self.states(moved), {('甲', 'oral'): 'received'})
        self.rejects(409, 'item_has_move', self.lab.visit, '/move', dict(request, number='M02', targets=[['甲', 'oral']]))

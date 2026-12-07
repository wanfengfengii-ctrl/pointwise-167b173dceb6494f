import json

from station.gateway import ApiError
from station.store import initialize_station_db
from tests.support import HttpCase, SEED, scenario


class VisitTests(HttpCase):
    def test_compatible_assignment(self):
        order = self.lab.assignment(members=('甲',))
        self.assertEqual(order['items'], [['甲', 'touch'], ['甲', 'oral']])
        status = self.lab.visit('/progress', {'visit': 'T01'})['items']
        actual = [[row['member'], row['project'], row['station'], row['state']] for row in status]
        expected = [['甲', 'touch', 'east', 'ready'], ['甲', 'oral', 'east', 'ready']]
        self.assertEqual(actual, expected)
        scenario('V1', {'edition': 'R1', 'visit': 'T01', 'station': 'east'},
                 [['甲', 'touch'], ['甲', 'oral']], order['items'], expected, actual,
                 ['program/eligibility.py', 'visit/assignments.py', 'station/intake.py', 'visit/progress.py'],
                 'R1 东站兼容两种形式，每个具名项目各有一项资格')

    def test_reject_incompatible_station(self):
        body = {'visit': 'T02', 'edition': 'R1', 'placements': [
            {'member': '甲', 'project': 'touch', 'station': 'hall'},
        ]}
        error = self.rejects(422, 'incompatible_placement', self.lab.visit, '/assign', body)
        absent = self.rejects(404, 'initial_order_not_found', self.lab.visit, '/initial_order',
                              {'visit': 'T02', 'order': 'W01'})
        scenario('V2', body, 'incompatible_placement', error['error'],
                 'initial_order_not_found', absent['error'],
                 ['program/eligibility.py', 'visit/assignments.py', 'visit/work_orders.py'],
                 'R1 的 hall 只有口述能力')

    def test_station_scope(self):
        body = {'visit': 'T01', 'edition': 'R1', 'placements': [
            {'member': '甲', 'project': 'touch', 'station': 'east'},
            {'member': '甲', 'project': 'oral', 'station': 'east'},
        ]}
        order = self.lab.visit('/assign', body)['orders'][0]
        request = {'visit': 'T01', 'order': order['order'], 'station': 'west'}
        self.rejects(422, 'wrong_station', self.lab.visit, '/load', request)
        self.assertEqual(self.lab.station('west', '/executables', {'visit': 'T01'}), [])
        request['station'] = 'east'
        loaded = self.lab.visit('/load', request)
        self.assertEqual(loaded['items'], [['甲', 'touch'], ['甲', 'oral']])

    def test_pinned_revision(self):
        self.lab.assignment(members=('甲',))
        revision = json.loads(SEED.read_text(encoding='utf-8'))
        revision['edition'] = 'R2'
        revision['stations'][2]['forms'].append('touch')
        self.assertTrue(self.lab.visit('/register_edition', revision)['created'])
        placements = [{'member': '乙', 'project': 'touch', 'station': 'hall'}]
        self.rejects(422, 'incompatible_placement', self.lab.visit, '/assign',
                     {'visit': 'old', 'edition': 'R1', 'placements': placements})
        self.rejects(422, 'incompatible_placement', self.lab.visit, '/move',
                     {'visit': 'T01', 'number': 'M01', 'origin_order': 'W01',
                      'destination': 'hall', 'targets': [['甲', 'touch']]})
        self.rejects(404, 'move_not_found', self.lab.visit, '/move_status', {'visit': 'T01', 'number': 'M01'})
        order = self.lab.visit('/assign', {'visit': 'new', 'edition': 'R2', 'placements': placements})['orders'][0]
        self.assertEqual(order['station'], 'hall')
        self.assertEqual(self.lab.visit('/load', {'visit': 'new', 'station': 'hall', 'order': order['order']})['items'],
                         [['乙', 'touch']])

    def test_no_partial_order(self):
        body = {'visit': 'bad', 'edition': 'R1', 'placements': [
            {'member': '甲', 'project': 'oral', 'station': 'east'},
            {'member': '乙', 'project': 'touch', 'station': 'hall'},
        ]}
        self.rejects(422, 'incompatible_placement', self.lab.visit, '/assign', body)
        self.lab.reopen()
        self.rejects(404, 'visit_not_found', self.lab.visit, '/progress', {'visit': 'bad'})
        self.rejects(404, 'initial_order_not_found', self.lab.visit, '/load',
                     {'visit': 'bad', 'station': 'east', 'order': 'W01'})
        self.assertEqual(self.lab.station('east', '/executables', {'visit': 'bad'}), [])

    def test_seed_idempotent(self):
        self.lab.assignment(members=('甲',))
        receipt = self.lab.delivery('east', 'T01', 'W01', '甲', 'touch', 'E01')
        old = self.lab.visit('/edition', {'edition': 'R1'})
        revision = json.loads(SEED.read_text(encoding='utf-8'))
        revision['edition'] = 'R2'
        revision['stations'][2]['forms'].append('touch')
        self.assertTrue(self.lab.visit('/register_edition', revision)['created'])
        new = self.lab.visit('/edition', {'edition': 'R2'})
        revision['edition'] = 'R1'
        self.assertFalse(self.lab.visit('/register_edition', revision)['created'])
        with self.assertRaises(ApiError) as wrong_station:
            initialize_station_db(self.lab.station_db('east'), 'west')
        self.assertEqual(wrong_station.exception.code, 'station_identity_conflict')
        self.lab.reopen()
        self.assertEqual(self.lab.visit('/edition', {'edition': 'R1'}), old)
        self.assertEqual(self.lab.visit('/edition', {'edition': 'R2'}), new)
        self.assertEqual(self.lab.delivery('east', 'T01', 'W01', '甲', 'touch', 'E01'), receipt)
        self.assertEqual(self.lab.visit('/load', {'visit': 'T01', 'station': 'east', 'order': 'W01'})['items'],
                         [['甲', 'oral']])

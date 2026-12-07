from completion.evidence import ConflictingReceipts, index_receipts
from station.gateway import StationReplyUnknown
from station.receipts import Receipt
from tests.support import HttpCase, scenario


class CompletionTests(HttpCase):
    def test_named_missing_item(self):
        self.lab.assignment(members=('甲',))
        self.lab.delivery('east', 'T01', 'W01', '甲', 'touch', 'E01')
        request = {'visit': 'T01', 'number': 'C01'}
        result = self.lab.visit('/close_visit', request)
        self.assertEqual(result, {'visit': 'T01', 'state': 'incomplete', 'missing': [
            {'member': '甲', 'project': 'oral'},
        ]})
        absent = self.rejects(404, 'completion_not_found', self.lab.visit, '/read_visit', {'number': 'C01'})
        scenario('V7', request, [{'member': '甲', 'project': 'oral'}], result['missing'],
                 'completion_not_found', absent['error'],
                 ['completion/evidence.py', 'completion/coverage.py', 'completion/issue.py'],
                 '甲必做触读和口述，只有触读一份实绩')

    def test_fixed_record_after_move(self):
        self.lab.assignment()
        first = self.lab.delivery('east', 'T01', 'W01', '甲', 'touch', 'E01')
        moved = self.lab.visit('/move', {'visit': 'T01', 'number': 'M01', 'origin_order': 'W01',
                                        'destination': 'west', 'targets': [['甲', 'oral'], ['乙', 'touch']]})
        grants = {(row['member'], row['project']): row['order'] for row in moved['ready']}
        second = self.lab.delivery('west', 'T01', grants['甲', 'oral'], '甲', 'oral', 'W01')
        third = self.lab.delivery('west', 'T01', grants['乙', 'touch'], '乙', 'touch', 'W02')
        fourth = self.lab.delivery('east', 'T01', 'W01', '乙', 'oral', 'E03')
        issued = self.lab.visit('/close_visit', {'visit': 'T01', 'number': 'C01'})
        self.assertEqual(issued['state'], 'issued')
        record = issued['record']
        self.assertEqual(record['required'], [['甲', 'touch'], ['甲', 'oral'], ['乙', 'touch'], ['乙', 'oral']])
        self.assertEqual(record['items'], [first, second, third, fourth])
        stations = [row['station'] for row in record['items']]
        self.assertEqual(stations, ['east', 'west', 'west', 'east'])
        self.lab.reopen()
        readback = self.lab.visit('/read_visit', {'number': 'C01'})
        self.assertEqual(readback, record)
        self.assertEqual(self.lab.visit('/close_visit', {'visit': 'T01', 'number': 'C02'}), issued)
        self.rejects(404, 'completion_not_found', self.lab.visit, '/read_visit', {'number': 'C02'})
        scenario('V8', {'visit': 'T01', 'number': 'C01'}, ['east', 'west', 'west', 'east'], stations,
                 record, readback,
                 ['completion/evidence.py', 'completion/coverage.py', 'completion/issue.py', 'completion/archive.py'],
                 '按具名编排顺序比对四次首次办理的原始 HTTP 回应，再按原号重读')

    def test_empty_site_and_unreachable_site_have_different_results(self):
        self.lab.assignment(members=('甲',))
        request = {'visit': 'T01', 'number': 'C01'}
        empty = self.lab.visit('/close_visit', request)
        self.assertEqual(empty['missing'], [{'member': '甲', 'project': 'touch'}, {'member': '甲', 'project': 'oral'}])
        self.lab.stop('east')
        with self.assertRaises(StationReplyUnknown):
            self.lab.visit('/close_visit', request)
        self.rejects(404, 'completion_not_found', self.lab.visit, '/read_visit', {'number': 'C01'})

    def test_duplicate_evidence_and_conflicting_receipts(self):
        east = Receipt('E01', 'east-original', 'east', 'T01', 'W01', '甲', 'touch')
        west = Receipt('W01', 'west-original', 'west', 'T01', 'H01', '甲', 'touch')
        self.assertEqual(index_receipts([east, east]), {('甲', 'touch'): east})
        with self.assertRaises(ConflictingReceipts):
            index_receipts([east, west])

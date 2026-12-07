import json

from station.gateway import StationReplyUnknown
from tests.support import HttpCase, ROOT, scenario


class DayTests(HttpCase):
    def test_teaching_day(self):
        sample = json.loads((ROOT / 'examples' / 'day.json').read_text(encoding='utf-8'))
        assignment = sample['assignment']
        visit = assignment['visit']
        edition = self.lab.visit('/edition', {'edition': assignment['edition']})
        self.assertEqual(edition['required_rule'], 'selected_items')
        orders = self.lab.visit('/assign', assignment)['orders']
        self.assertEqual(len(orders), 1)
        original = orders[0]['order']
        self.assertEqual(orders[0]['station'], 'east')
        loaded = self.lab.visit('/load', {'visit': visit, 'order': original, 'station': 'east'})
        self.assertEqual(loaded['items'], [['甲', 'touch'], ['甲', 'oral'], ['乙', 'touch'], ['乙', 'oral']])
        start = sample['initial_delivery']
        arguments = ('east', visit, original, start['member'], start['project'], start['number'])
        self.lab.cut('east', '/deliver', number=start['number'])
        with self.assertRaises(StationReplyUnknown):
            self.lab.delivery(*arguments)
        first = self.lab.delivery(*arguments)
        self.assertEqual(first['station'], 'east')
        delayed = self.lab.queue_delivery('east', visit, original, '乙', 'touch', sample['late_number'])
        request = dict(sample['transfer'], visit=visit, origin_order=original)
        self.lab.cut('east', '/release_item', member='乙', project='touch')
        moved = self.lab.visit('/move', request)
        self.assertEqual(len(moved['ready']), 1)
        grant = moved['ready'][0]
        self.assertEqual((grant['member'], grant['project']), ('甲', 'oral'))
        second = self.lab.delivery('west', visit, grant['order'], '甲', 'oral', sample['receiver_numbers']['oral'])
        self.lab.reopen()
        recovered = self.lab.visit('/move_status', {'visit': visit, 'number': request['number']})
        self.assertEqual(len(recovered['ready']), 2)
        receiver = next(row for row in recovered['ready'] if row['member'] == '乙')
        self.assertEqual(receiver['project'], 'touch')
        third = self.lab.delivery('west', visit, receiver['order'], '乙', 'touch', sample['receiver_numbers']['touch'])
        self.rejects(409, 'no_first_delivery_right', delayed)
        closure = {'visit': visit, 'number': sample['completion_number']}
        missing = self.lab.visit('/close_visit', closure)['missing']
        expected_missing = [{'member': '乙', 'project': 'oral'}]
        self.assertEqual(missing, expected_missing)
        fourth = self.lab.delivery('east', visit, original, '乙', 'oral', sample['supplement_number'])
        issued = self.lab.visit('/close_visit', closure)['record']
        self.assertEqual(issued['items'], [first, second, third, fourth])
        expected = [['甲', 'touch', 'east'], ['甲', 'oral', 'west'], ['乙', 'touch', 'west'], ['乙', 'oral', 'east']]
        actual = [[row['member'], row['project'], row['station']] for row in issued['items']]
        self.assertEqual(actual, expected)
        self.lab.reopen()
        self.assertEqual(self.lab.visit('/read_visit', {'number': closure['number']}), issued)
        scenario('V8', sample, expected_missing, missing, expected, actual,
                 ['visit/assignments.py', 'station/delivery.py', 'station/release.py', 'transfer/handover.py',
                  'completion/coverage.py', 'completion/archive.py'],
                 '手算四条必做项目各自的首次站点，按四份原执核对结程，再从重开后的协调库领取')
        print(json.dumps({'day': visit, 'missing_before_supplement': missing, 'completion': issued},
                         ensure_ascii=False, sort_keys=True), flush=True)

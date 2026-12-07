from station.gateway import StationReplyUnknown
from tests.support import HttpCase, scenario


class StationTests(HttpCase):
    def test_retry_original_receipt(self):
        self.lab.assignment(members=('甲',))
        self.lab.cut('east', '/deliver', number='E01')
        request = ('east', 'T01', 'W01', '甲', 'touch', 'E01')
        with self.assertRaises(StationReplyUnknown):
            self.lab.delivery(*request)
        stored = self.lab.station('east', '/receipts', {'visit': 'T01'})
        self.assertEqual(len(stored), 1)
        self.assertEqual({key: stored[0][key] for key in ('station', 'visit', 'order', 'member', 'project', 'number')},
                         dict(station='east', visit='T01', order='W01', member='甲', project='touch', number='E01'))
        self.lab.reopen()
        replay = self.lab.delivery(*request)
        self.assertEqual(replay, stored[0])
        error = self.rejects(409, 'delivery_number_conflict', self.lab.delivery,
                             'east', 'T01', 'W01', '甲', 'oral', 'E01')
        self.rejects(409, 'no_first_delivery_right', self.lab.delivery,
                     'east', 'T01', 'W01', '甲', 'touch', 'E90')
        self.assertEqual(self.lab.station('east', '/receipts', {'visit': 'T01'}), stored)
        progress = self.lab.visit('/progress', {'visit': 'T01'})['items']
        self.assertEqual([row['state'] for row in progress], ['done', 'ready'])
        self.assertEqual(progress[0]['receipt'], replay['receipt'])
        scenario('V3', {'visit': 'T01', 'number': 'E01', 'item': ['甲', 'touch']}, stored[0], replay,
                 ['done', 'ready', 'delivery_number_conflict'],
                 [row['state'] for row in progress] + [error['error']],
                 ['station/delivery.py', 'station/receipts.py', 'visit/progress.py'],
                 '提交后截断 HTTP 回应，直接读取站内唯一原执，与重开复领及具名进度对照')

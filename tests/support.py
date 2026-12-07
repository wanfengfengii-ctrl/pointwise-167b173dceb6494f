import json
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock, Thread

from station.gateway import ApiError, StationGateway, post_json
from station.service import create_station_handler
from station.store import initialize_station_db
from visit.service import create_visit_handler, initialize_coordinator


ROOT = Path(__file__).resolve().parents[1]
SEED = ROOT / 'examples' / 'teaching.json'
STATIONS = ('east', 'west', 'hall')


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, code_paths, oracle):
    values = dict(case_id=case_id, input=inputs, expected=expected, actual=actual,
                  downstream_expected=downstream_expected, downstream_actual=downstream_actual,
                  code_paths=code_paths, oracle=oracle)
    print('POINTWISE_SCENARIO ' + json.dumps(values, ensure_ascii=False, sort_keys=True), flush=True)


class Lab:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.running = {}
        self.cuts = []
        self.lock = Lock()

    def station_db(self, name):
        return self.directory / f'{name}.sqlite'

    def cut(self, station, route, **match):
        with self.lock:
            self.cuts.append((station, route, match))

    def _after_operation(self, name, route, body, result):
        with self.lock:
            for index, (station, path, match) in enumerate(self.cuts):
                if station == name and path == route and all(body.get(key) == value for key, value in match.items()):
                    del self.cuts[index]
                    return True
        return False

    def _start(self, name, handler):
        server = ThreadingHTTPServer(('127.0.0.1', 0), handler)
        thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
        thread.start()
        self.running[name] = server, thread

    def _base(self, name):
        return f'http://127.0.0.1:{self.running[name][0].server_port}'

    def start(self):
        for name in STATIONS:
            db = self.station_db(name)
            initialize_station_db(db, name)
            self._start(name, create_station_handler(
                db, name, lambda route, body, result, station=name: self._after_operation(station, route, body, result),
            ))
        self.gateway = StationGateway({station: self._base(station) for station in STATIONS})
        database = self.directory / 'coordinator.sqlite'
        initialize_coordinator(database, SEED)
        self._start('coordinator', create_visit_handler(database, self.gateway))

    def stop(self, name):
        server, thread = self.running.pop(name)
        server.shutdown()
        server.server_close()
        thread.join()

    def close(self):
        for name in reversed(tuple(self.running)):
            self.stop(name)

    def reopen(self):
        self.close()
        self.start()

    def visit(self, route, body):
        return post_json(self._base('coordinator'), route, body)

    def station(self, name, route, body):
        return post_json(self._base(name), route, body)

    def delivery(self, name, visit, order, member, project, number):
        return self.station(name, '/deliver', dict(station=name, visit=visit, order=order,
                                                  member=member, project=project, number=number))

    def queue_delivery(self, name, visit, order, member, project, number):
        arguments = (name, visit, order, member, project, number)
        return lambda: self.delivery(*arguments)

    def assignment(self, visit='T01', members=('甲', '乙')):
        body = {'visit': visit, 'edition': 'R1', 'placements': [
            {'member': member, 'project': project, 'station': 'east'}
            for member in members for project in ('touch', 'oral')
        ]}
        order = self.visit('/assign', body)['orders'][0]
        self.visit('/load', {'visit': visit, 'order': order['order'], 'station': 'east'})
        return order


class HttpCase(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.lab = Lab(temporary.name)
        self.addCleanup(self.lab.close)
        self.lab.start()

    def rejects(self, status, code, operation, *args):
        with self.assertRaises(ApiError) as raised:
            operation(*args)
        self.assertEqual((raised.exception.status, raised.exception.code), (status, code))
        return raised.exception.document()

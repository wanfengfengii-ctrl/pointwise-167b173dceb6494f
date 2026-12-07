import argparse
from contextlib import closing
from dataclasses import asdict, fields
from http.server import ThreadingHTTPServer

from station.delivery import deliver
from station.gateway import ApiError, create_json_handler, text_field
from station.intake import HandoffIdentity, list_executable_items, load, read_handoff_order, register_handoff_order
from station.merge import register_merge
from station.receipts import list_visit_receipts
from station.release import read_release_result, release_item
from station.store import initialize_station_db, open_station_db
from visit.work_orders import parse_order


def _identity(body):
    return HandoffIdentity(**{field.name: text_field(body, field.name) for field in fields(HandoffIdentity)})


def create_station_handler(path, station, after_operation=None):
    def dispatch(route, body):
        with closing(open_station_db(path)) as db:
            if route == '/load':
                return load(db, station, parse_order(body))
            if route == '/deliver':
                if text_field(body, 'station') != station:
                    raise ApiError(422, 'wrong_station', station=station)
                arguments = (text_field(body, key) for key in ('visit', 'order', 'member', 'project', 'number'))
                return asdict(deliver(db, station, *arguments))
            if route == '/executables':
                order = text_field(body, 'order') if body.get('order') is not None else None
                return list_executable_items(db, text_field(body, 'visit'), order)
            if route == '/receipts':
                return [asdict(row) for row in list_visit_receipts(db, text_field(body, 'visit'))]
            if route == '/register_merge':
                return register_merge(db, station, body)
            identity = _identity(body)
            if route == '/release_item':
                return asdict(release_item(db, station, identity))
            if route == '/read_release_result':
                fact = read_release_result(db, station, identity)
                return asdict(fact) if fact is not None else None
            if route == '/register_handoff_order':
                return register_handoff_order(db, station, identity)
            return read_handoff_order(db, station, identity)

    routes = {
        '/load', '/deliver', '/executables', '/receipts', '/release_item',
        '/read_release_result', '/register_handoff_order', '/read_handoff_order',
        '/register_merge',
    }
    return create_json_handler(routes, dispatch, after_operation)


def main():
    parser = argparse.ArgumentParser(description='Run one exhibit station')
    parser.add_argument('--station', required=True)
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    args = parser.parse_args()
    initialize_station_db(args.db, args.station)
    handler = create_station_handler(args.db, args.station)
    with ThreadingHTTPServer(('127.0.0.1', args.port), handler) as server:
        print(f'Station {args.station} listening on {server.server_port}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()

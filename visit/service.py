import argparse
import json
from contextlib import closing
from dataclasses import asdict
from http.server import ThreadingHTTPServer
from pathlib import Path

from completion.archive import RECORD_SCHEMA, read_record_document
from completion.evidence import index_receipts, station_receipts
from completion.issue import close_visit
from merge.service import handle_merge
from merge.store import MERGE_SCHEMA
from program.catalog import ITEM_SCHEMA, list_items
from program.revisions import EDITION_SCHEMA, get_edition, register_edition
from program.seed import SEED_SCHEMA, initialize_program, parse_edition
from program.stations import CAPABILITY_SCHEMA, list_station_capabilities
from station.gateway import ApiError, StationGateway, StationReplyUnknown, create_json_handler, text_field
from station.store import open_database, write_transaction
from transfer.requests import MOVE_SCHEMA, MOVE_ITEM_SCHEMA, move
from transfer.status import move_status, recorded_outcomes, visit_stations
from visit.assignments import assign
from visit.groups import PLACEMENT_SCHEMA, VISIT_SCHEMA, get_plan
from visit.progress import summarize_progress
from visit.work_orders import ORDER_SCHEMA, get_initial_order


COORDINATOR_SCHEMA = (
    EDITION_SCHEMA, ITEM_SCHEMA, CAPABILITY_SCHEMA, SEED_SCHEMA, VISIT_SCHEMA,
    PLACEMENT_SCHEMA, ORDER_SCHEMA, MOVE_SCHEMA, MOVE_ITEM_SCHEMA, RECORD_SCHEMA,
    MERGE_SCHEMA,
)


def initialize_coordinator(path, seed):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(open_database(path)) as db:
        with write_transaction(db):
            for statement in COORDINATOR_SCHEMA:
                db.execute(statement)
        initialize_program(db, seed)


def _register(db, body):
    edition, items, stations = parse_edition(body)
    with write_transaction(db):
        created = register_edition(db, edition, items, stations)
    return {'edition': edition.edition, 'created': created}


def _edition(db, body):
    edition = text_field(body, 'edition')
    if get_edition(db, edition) is None:
        raise ApiError(404, 'edition_not_found', edition=edition)
    return {
        'edition': edition,
        'items': [asdict(item) for item in list_items(db, edition)],
        'stations': [asdict(entry) for entry in list_station_capabilities(db, edition)],
        'required_rule': 'selected_items',
    }


def _progress(db, gateway, visit):
    plan = get_plan(db, visit)
    moves = recorded_outcomes(db, visit)
    receipts = []
    executable = {}
    unavailable = set()
    for station in visit_stations(db, plan):
        try:
            receipts.extend(station_receipts(gateway, station, visit))
            for item in gateway.list_executable_items(station, visit):
                executable[station, item['member'], item['project']] = item['order']
        except StationReplyUnknown:
            unavailable.add(station)
    return {'visit': visit, 'items': summarize_progress(
        plan, index_receipts(receipts), executable, moves, unavailable,
    )}


def create_visit_handler(path, gateway):
    def dispatch(route, body):
        with closing(open_database(path)) as db:
            if route == '/edition':
                return _edition(db, body)
            if route == '/register_edition':
                return _register(db, body)
            if route == '/assign':
                return {'orders': [asdict(order) for order in assign(db, body, gateway.stations)]}
            if route == '/read_visit':
                return read_record_document(db, text_field(body, 'number'))
            if route == '/merge_members':
                return handle_merge(db, gateway, body)
            visit = text_field(body, 'visit')
            if route == '/initial_order':
                return asdict(get_initial_order(db, visit, text_field(body, 'order')))
            if route == '/load':
                order = get_initial_order(db, visit, text_field(body, 'order'))
                return gateway.load(text_field(body, 'station'), order)
            if route == '/progress':
                return _progress(db, gateway, visit)
            if route == '/move':
                return move(db, gateway, body)
            number = text_field(body, 'number')
            if route == '/move_status':
                return move_status(db, gateway, visit, number)
            return close_visit(db, gateway, visit, number)

    routes = {
        '/edition', '/register_edition', '/assign', '/initial_order', '/load',
        '/progress', '/move', '/move_status', '/close_visit', '/read_visit',
        '/merge_members',
    }
    return create_json_handler(routes, dispatch)


def main():
    parser = argparse.ArgumentParser(description='Run the exhibit visit coordinator')
    parser.add_argument('--db', required=True)
    parser.add_argument('--seed', default='examples/teaching.json')
    parser.add_argument('--config', default='run.json')
    args = parser.parse_args()
    with Path(args.config).open(encoding='utf-8') as config_file:
        config = json.load(config_file)
    initialize_coordinator(args.db, args.seed)
    gateway = StationGateway(config['stations'])
    handler = create_visit_handler(args.db, gateway)
    with ThreadingHTTPServer(('127.0.0.1', config['port']), handler) as server:
        print(f'Coordinator listening on {server.server_port}', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()

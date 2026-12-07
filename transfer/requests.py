import json
from dataclasses import dataclass

from merge.store import merge_blocks_target
from station.gateway import ApiError, array_field, text_field
from station.store import write_transaction
from transfer.handover import advance_handover
from transfer.qualification import qualify_targets
from visit.groups import parse_item_key


MOVE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS move_requests (
    visit TEXT NOT NULL REFERENCES visits(visit),
    number TEXT NOT NULL,
    origin_order TEXT NOT NULL,
    destination TEXT NOT NULL,
    targets TEXT NOT NULL,
    PRIMARY KEY (visit, number),
    FOREIGN KEY (visit, origin_order) REFERENCES initial_orders(visit, order_id)
)
'''
MOVE_ITEM_SCHEMA = '''
CREATE TABLE IF NOT EXISTS move_items (
    visit TEXT NOT NULL, number TEXT NOT NULL, member TEXT NOT NULL, project TEXT NOT NULL,
    outcome TEXT,
    PRIMARY KEY (visit, number, member, project),
    UNIQUE (visit, member, project),
    FOREIGN KEY (visit, number) REFERENCES move_requests(visit, number),
    FOREIGN KEY (visit, member, project) REFERENCES placements(visit, member, project)
)
'''


@dataclass(frozen=True)
class MoveRequest:
    visit: str
    number: str
    origin_order: str
    destination: str
    targets: tuple[tuple[str, str], ...]


def get_move_request(db, visit, number):
    row = db.execute(
        'SELECT origin_order, destination, targets FROM move_requests WHERE visit = ? AND number = ?',
        (visit, number),
    ).fetchone()
    if row is None:
        raise ApiError(404, 'move_not_found', visit=visit, number=number)
    return MoveRequest(visit, number, row['origin_order'], row['destination'],
                       tuple(map(tuple, json.loads(row['targets']))))


def _register(db, request, routed_stations):
    with write_transaction(db):
        try:
            current = get_move_request(db, request.visit, request.number)
        except ApiError as error:
            if error.code != 'move_not_found':
                raise
        else:
            if request != current:
                raise ApiError(409, 'move_number_conflict', number=request.number)
            return current
        qualify_targets(db, request.visit, request.origin_order, request.destination,
                        request.targets, routed_stations)
        for member, project in request.targets:
            occupied = db.execute(
                'SELECT number FROM move_items WHERE visit = ? AND member = ? AND project = ?',
                (request.visit, member, project),
            ).fetchone()
            if occupied is not None:
                raise ApiError(409, 'item_has_move', member=member, project=project, number=occupied['number'])
        db.execute(
            '''INSERT INTO move_requests(visit, number, origin_order, destination, targets)
               VALUES (?, ?, ?, ?, ?)''',
            (request.visit, request.number, request.origin_order, request.destination, json.dumps(request.targets)),
        )
        db.executemany(
            'INSERT INTO move_items(visit, number, member, project) VALUES (?, ?, ?, ?)',
            [(request.visit, request.number, *key) for key in request.targets],
        )
    return request


def move(db, gateway, body):
    visit, number, origin_order, destination = (
        text_field(body, field) for field in ('visit', 'number', 'origin_order', 'destination')
    )
    targets = tuple(sorted({parse_item_key(key) for key in array_field(body, 'targets')}))
    request = MoveRequest(visit, number, origin_order, destination, targets)
    for member, project in request.targets:
        if merge_blocks_target(db, visit, member, project) is not None:
            raise ApiError(409, 'merge_blocks_move', visit=visit, member=member, project=project)
    return advance_handover(db, gateway, _register(db, request, gateway.stations))

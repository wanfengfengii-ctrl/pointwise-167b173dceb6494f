import json
from dataclasses import asdict, dataclass

from station.gateway import ApiError
from station.store import station_write
from visit.work_orders import WorkOrder


@dataclass(frozen=True)
class HandoffIdentity:
    visit: str
    number: str
    source: str
    origin_order: str
    destination: str
    member: str
    project: str

    @property
    def key(self):
        return self.member, self.project


def _order_row(db, visit, order):
    return db.execute(
        'SELECT body, kind, binding FROM orders WHERE visit = ? AND order_id = ?', (visit, order),
    ).fetchone()


def _register(db, station, order, kind, identity=None):
    if order.station != station:
        raise ApiError(422, 'wrong_station', expected=order.station, station=station)
    body = json.dumps(asdict(order), sort_keys=True)
    binding = json.dumps(asdict(identity), sort_keys=True) if identity is not None else None
    existing = _order_row(db, order.visit, order.order)
    if existing is not None:
        if (existing['body'], existing['kind'], existing['binding']) != (body, kind, binding):
            raise ApiError(409, 'work_order_conflict', order=order.order)
        return
    for member, project in order.items:
        if db.execute(
            'SELECT 1 FROM order_items WHERE visit = ? AND member = ? AND project = ?',
            (order.visit, member, project),
        ).fetchone():
            raise ApiError(409, 'item_already_registered', member=member, project=project)
    db.execute(
        'INSERT INTO orders(visit, order_id, body, kind, binding) VALUES (?, ?, ?, ?, ?)',
        (order.visit, order.order, body, kind, binding),
    )
    db.executemany(
        '''INSERT INTO order_items(visit, order_id, member, project, position, state)
           VALUES (?, ?, ?, ?, ?, 'ready')''',
        [(order.visit, order.order, *key, index) for index, key in enumerate(order.items)],
    )


def load(db, station, order):
    with station_write(db):
        _register(db, station, order, 'initial')
        items = list_executable_items(db, order.visit, order.order)
    return {'visit': order.visit, 'order': order.order, 'station': station,
            'items': [[row['member'], row['project']] for row in items]}


def get_order_item(db, visit, order, member, project):
    return db.execute(
        '''SELECT order_items.state, orders.kind FROM order_items
           JOIN orders USING (visit, order_id)
           WHERE visit = ? AND order_id = ? AND member = ? AND project = ?''',
        (visit, order, member, project),
    ).fetchone()


def list_executable_items(db, visit, order=None):
    statement = '''SELECT order_id AS "order", member, project FROM order_items
                   WHERE visit = ? AND state = 'ready' '''
    parameters = (visit,)
    if order is not None:
        statement += 'AND order_id = ? '
        parameters += (order,)
    return [dict(row) for row in db.execute(statement + 'ORDER BY order_id, position', parameters)]


def _handoff_number(identity):
    return json.dumps(['H', identity.number, *identity.key], ensure_ascii=False, separators=(',', ':'))


def register_handoff_order(db, station, identity):
    order = WorkOrder(identity.visit, _handoff_number(identity), identity.destination, (identity.key,))
    with station_write(db):
        _register(db, station, order, 'handoff', identity)
        return read_handoff_order(db, station, identity)


def read_handoff_order(db, station, identity):
    if identity.destination != station:
        raise ApiError(422, 'wrong_station', expected=identity.destination, station=station)
    order = _handoff_number(identity)
    existing = _order_row(db, identity.visit, order)
    if existing is None:
        return None
    if existing['kind'] != 'handoff' or json.loads(existing['binding']) != asdict(identity):
        raise ApiError(409, 'handoff_order_conflict', order=order)
    return {'order': order, 'station': station, 'identity': asdict(identity)}

import json
from dataclasses import dataclass

from station.gateway import ApiError, array_field, text_field
from visit.groups import parse_item_key


ORDER_SCHEMA = '''
CREATE TABLE IF NOT EXISTS initial_orders (
    visit TEXT NOT NULL REFERENCES visits(visit),
    order_id TEXT NOT NULL,
    station TEXT NOT NULL,
    items TEXT NOT NULL,
    PRIMARY KEY (visit, order_id),
    UNIQUE (visit, station)
)
'''


@dataclass(frozen=True)
class WorkOrder:
    visit: str
    order: str
    station: str
    items: tuple[tuple[str, str], ...]


def parse_order(document):
    items = tuple(parse_item_key(item) for item in array_field(document, 'items'))
    if len(set(items)) != len(items):
        raise ApiError(422, 'duplicate_item')
    visit, order, station = (text_field(document, field) for field in ('visit', 'order', 'station'))
    return WorkOrder(visit, order, station, items)


def build_initial_orders(plan):
    per_station = {}
    for placement in plan.placements:
        per_station.setdefault(placement.station, []).append(placement.key)
    return [
        WorkOrder(plan.visit, f'W{index:02d}', station, tuple(items))
        for index, (station, items) in enumerate(per_station.items(), start=1)
    ]


def save_initial_orders(db, orders):
    db.executemany(
        'INSERT INTO initial_orders(visit, order_id, station, items) VALUES (?, ?, ?, ?)',
        [(order.visit, order.order, order.station, json.dumps(order.items)) for order in orders],
    )


def get_initial_order(db, visit, order):
    row = db.execute(
        'SELECT station, items FROM initial_orders WHERE visit = ? AND order_id = ?', (visit, order),
    ).fetchone()
    if row is None:
        raise ApiError(404, 'initial_order_not_found', visit=visit, order=order)
    return WorkOrder(visit, order, row['station'], tuple(map(tuple, json.loads(row['items']))))

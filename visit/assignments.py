from program.eligibility import check_placement
from station.gateway import ApiError, array_field, text_field
from station.store import write_transaction
from visit.groups import VisitPlan, parse_placement, save_plan
from visit.work_orders import build_initial_orders, save_initial_orders


def assign(db, document, routed_stations):
    visit = text_field(document, 'visit')
    edition = text_field(document, 'edition')
    placements = tuple(parse_placement(row) for row in array_field(document, 'placements'))
    if len({row.key for row in placements}) != len(placements):
        raise ApiError(422, 'duplicate_item')
    with write_transaction(db):
        if db.execute('SELECT 1 FROM visits WHERE visit = ?', (visit,)).fetchone():
            raise ApiError(409, 'visit_already_assigned', visit=visit)
        check_placement(db, edition, placements)
        for item in placements:
            if item.station not in routed_stations:
                raise ApiError(422, 'unconfigured_station', station=item.station)
        plan = VisitPlan(visit, edition, placements)
        orders = build_initial_orders(plan)
        save_plan(db, plan)
        save_initial_orders(db, orders)
    return orders

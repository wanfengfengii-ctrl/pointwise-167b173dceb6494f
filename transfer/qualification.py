from program.eligibility import check_placement
from station.gateway import ApiError
from visit.groups import Placement, get_plan
from visit.work_orders import get_initial_order


def qualify_targets(db, visit, origin_order, destination, targets, routed_stations):
    plan = get_plan(db, visit)
    original = get_initial_order(db, visit, origin_order)
    if destination == original.station:
        raise ApiError(422, 'same_station', station=destination)
    original_items = set(original.items)
    outside = [key for key in targets if key not in original_items]
    if outside:
        raise ApiError(422, 'targets_outside_origin_order', items=outside)
    placements = [Placement(member, project, destination) for member, project in targets]
    check_placement(db, plan.edition, placements)
    if destination not in routed_stations:
        raise ApiError(422, 'unconfigured_station', station=destination)

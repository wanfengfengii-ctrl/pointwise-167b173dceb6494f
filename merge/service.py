"""POST /merge_members orchestration: qualify, verify stations, propagate, persist."""
from dataclasses import asdict

from completion.evidence import station_receipts
from merge.store import (
    MERGE_FIELDS, common_move_registered, find_initial_order_for_item,
    get_merge_by_number, get_visit_merge, insert_merged_merge, insert_pending_merge,
    mark_merge_merged, visit_is_sealed,
)
from station.gateway import ApiError, HttpReply, StationReplyUnknown, text_field
from station.store import write_transaction
from visit.groups import get_plan


def _fields(body):
    return {name: text_field(body, name) for name in MERGE_FIELDS}


def _qualify(db, plan, fields, gateway):
    """Validate the two registrations and their unique common project.

    Returns ``(common_project, papers)`` where papers describes the two old
    paper sheets carrying the common item, one per registration.
    """
    visit = fields['visit']
    primary = fields['primary']
    duplicate = fields['duplicate']
    keeper = fields['keeper']

    projects_by_member = {}
    stations_by_key = {}
    for placement in plan.placements:
        projects_by_member.setdefault(placement.member, set()).add(placement.project)
        stations_by_key[placement.key] = placement.station

    if primary not in projects_by_member:
        raise ApiError(404, 'member_not_found', visit=visit, member=primary)
    if duplicate not in projects_by_member:
        raise ApiError(404, 'member_not_found', visit=visit, member=duplicate)
    if primary == duplicate:
        raise ApiError(409, 'merge_qualification_mismatch', visit=visit,
                       reason='same_registration')

    common = projects_by_member[primary] & projects_by_member[duplicate]
    if len(common) != 1:
        raise ApiError(409, 'merge_qualification_mismatch', visit=visit,
                       reason='common_project_count', common=sorted(common))
    project = next(iter(common))

    primary_station = stations_by_key[(primary, project)]
    duplicate_station = stations_by_key[(duplicate, project)]
    if primary_station == duplicate_station:
        raise ApiError(409, 'merge_qualification_mismatch', visit=visit,
                       reason='common_papers_same_station', project=project)
    if keeper not in gateway.stations:
        raise ApiError(409, 'merge_keeper_invalid', visit=visit, keeper=keeper)
    if keeper not in (primary_station, duplicate_station):
        raise ApiError(409, 'merge_keeper_not_common_station', visit=visit,
                       keeper=keeper, stations=[primary_station, duplicate_station])

    primary_order = find_initial_order_for_item(db, visit, primary, project)
    duplicate_order = find_initial_order_for_item(db, visit, duplicate, project)
    if primary_order is None or duplicate_order is None:
        raise ApiError(409, 'merge_qualification_mismatch', visit=visit,
                       reason='common_order_missing', project=project)
    papers = [
        {'member': primary, 'order': primary_order[0], 'station': primary_order[1]},
        {'member': duplicate, 'order': duplicate_order[0], 'station': duplicate_order[1]},
    ]
    return project, papers


def _verify_common_receipts(gateway, visit, project, primary, duplicate, papers):
    """Read the first-hand facts at both paper stations.

    Raises StationReplyUnknown when either station's facts cannot be read; the
    caller answers 202 and lets the original request be replayed.
    """
    receipts = []
    for paper in papers:
        station = paper['station']
        for receipt in station_receipts(gateway, station, visit):
            if receipt.project == project and receipt.member in (primary, duplicate):
                receipts.append(asdict(receipt))
    return receipts


def _registration(fields, project, papers, receipts):
    return {
        'visit': fields['visit'],
        'number': fields['number'],
        'primary': fields['primary'],
        'duplicate': fields['duplicate'],
        'project': project,
        'keeper': fields['keeper'],
        'papers': papers,
        'receipts': receipts,
    }


def _push_registration(gateway, registration, papers):
    for paper in papers:
        gateway.register_merge(paper['station'], registration)


def _pending():
    raise HttpReply(202, {'state': 'pending'})


def _settle(db, gateway, fields, existing, plan):
    project, papers = _qualify(db, plan, fields, gateway)
    moved = common_move_registered(
        db, fields['visit'], fields['primary'], fields['duplicate'], project,
    )
    if moved is not None:
        raise ApiError(409, 'merge_common_item_transferred',
                       visit=fields['visit'], project=project, number=moved['number'])

    try:
        receipts = _verify_common_receipts(
            gateway, fields['visit'], project,
            fields['primary'], fields['duplicate'], papers,
        )
    except StationReplyUnknown:
        if existing is None:
            with write_transaction(db):
                insert_pending_merge(db, fields, project)
        _pending()

    registration = _registration(fields, project, papers, receipts)
    try:
        _push_registration(gateway, registration, papers)
    except StationReplyUnknown:
        if existing is None:
            with write_transaction(db):
                insert_pending_merge(db, fields, project)
        _pending()

    with write_transaction(db):
        current = get_merge_by_number(db, fields['visit'], fields['number'])
        if current is None:
            insert_merged_merge(db, fields, project, registration)
        elif current.state == 'pending':
            mark_merge_merged(db, fields['visit'], fields['number'], registration)
        # A concurrent identical request may already have settled; its result
        # is the same five fields plus merged state.
    return {'state': 'merged', **fields}


def handle_merge(db, gateway, body):
    fields = _fields(body)
    visit = fields['visit']
    plan = get_plan(db, visit)

    same_number = get_merge_by_number(db, visit, fields['number'])
    if same_number is not None:
        if not same_number.matches(fields):
            raise ApiError(409, 'merge_number_conflict', number=fields['number'])
        if same_number.state == 'merged':
            return same_number.response()
        return _settle(db, gateway, fields, same_number, plan)

    another = get_visit_merge(db, visit)
    if another is not None:
        raise ApiError(409, 'merge_already_exists', visit=visit, number=another.number)
    if visit_is_sealed(db, visit):
        raise ApiError(409, 'visit_sealed', visit=visit)

    return _settle(db, gateway, fields, None, plan)

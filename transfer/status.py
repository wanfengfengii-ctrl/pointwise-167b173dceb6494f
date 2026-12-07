from transfer.handover import advance_handover, outcome_from_row
from transfer.requests import get_move_request


def move_status(db, gateway, visit, number):
    request = get_move_request(db, visit, number)
    return advance_handover(db, gateway, request)


def recorded_outcomes(db, visit):
    rows = db.execute('SELECT member, project, outcome FROM move_items WHERE visit = ?', (visit,))
    return {(row['member'], row['project']): outcome_from_row(row) for row in rows}


def visit_stations(db, plan):
    stations = {entry.station for entry in plan.placements}
    rows = db.execute('SELECT DISTINCT destination FROM move_requests WHERE visit = ?', (plan.visit,))
    stations.update(row['destination'] for row in rows)
    return sorted(stations)

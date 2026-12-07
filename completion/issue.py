from dataclasses import asdict

from completion.archive import VisitRecord, find_issued_record, store_record
from completion.coverage import calculate_coverage
from completion.evidence import collect_receipts
from station.store import write_transaction
from transfer.status import visit_stations
from visit.groups import get_plan


def _issued(record):
    return {'state': 'issued', 'record': asdict(record)}


def close_visit(db, gateway, visit, number):
    plan = get_plan(db, visit)
    previous = find_issued_record(db, visit, number)
    if previous is not None:
        return _issued(previous)
    receipts = collect_receipts(gateway, visit, visit_stations(db, plan))
    coverage = calculate_coverage(plan, receipts)
    with write_transaction(db):
        previous = find_issued_record(db, visit, number)
        if previous is not None:
            return _issued(previous)
        if coverage.missing:
            return {'visit': visit, 'state': 'incomplete', 'missing': [
                {'member': member, 'project': project} for member, project in coverage.missing
            ]}
        required = tuple(placement.key for placement in plan.placements)
        record = VisitRecord(visit, number, plan.edition, required, coverage.receipts)
        store_record(db, record)
        return _issued(record)

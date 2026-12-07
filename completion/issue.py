from dataclasses import asdict

from completion.archive import find_issued_document, store_record_document
from completion.coverage import calculate_coverage
from completion.evidence import collect_receipts
from completion.merge_close import build_merged_document
from merge.store import get_visit_merge
from station.gateway import HttpReply
from station.store import write_transaction
from transfer.status import visit_stations
from visit.groups import get_plan


def _issued(record):
    return {'state': 'issued', 'record': record}


def _incomplete(visit, missing):
    return {
        'visit': visit,
        'state': 'incomplete',
        'missing': [{'member': member, 'project': project} for member, project in missing],
    }


def _v1_document(visit, number, edition, plan, coverage):
    return {
        'visit': visit,
        'number': number,
        'edition': edition,
        'required': [list(placement.key) for placement in plan.placements],
        'items': [asdict(receipt) for receipt in coverage.receipts],
    }


def close_visit(db, gateway, visit, number):
    plan = get_plan(db, visit)
    previous = find_issued_document(db, visit, number)
    if previous is not None:
        return _issued(previous)

    merge = get_visit_merge(db, visit)
    if merge is not None and merge.state == 'pending':
        # The merge cannot be confirmed yet: no archive is produced and the
        # caller may resubmit the original merge request later.
        raise HttpReply(202, {'state': 'pending'})

    receipts = collect_receipts(gateway, visit, visit_stations(db, plan))
    with write_transaction(db):
        previous = find_issued_document(db, visit, number)
        if previous is not None:
            return _issued(previous)

        if merge is not None and merge.state == 'merged':
            document, missing = build_merged_document(plan, merge, number, receipts)
            if missing:
                return {'visit': visit, 'state': 'incomplete', 'missing': missing}
            store_record_document(db, number, visit, document)
            return _issued(document)

        coverage = calculate_coverage(plan, receipts)
        if coverage.missing:
            return _incomplete(visit, coverage.missing)
        document = _v1_document(visit, number, plan.edition, plan, coverage)
        store_record_document(db, number, visit, document)
        return _issued(document)

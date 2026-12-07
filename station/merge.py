"""Station-side support for merged duplicate registrations.

The coordinator pushes a fixed merge fact to every station carrying one of the
two original common-item papers.  The keeper station may accept the single
merged first delivery with either old paper; the two papers together can only
produce one receipt for the merged common project.  Merge state is persisted in
the station database so deliveries keep working while the coordinator is
unreachable.
"""
import json
import sqlite3

from station.gateway import ApiError, text_field
from station.receipts import Receipt
from station.store import station_write


def _parse_paper(row):
    if not isinstance(row, dict):
        raise ApiError(400, 'invalid_merge_paper')
    return {field: text_field(row, field) for field in ('member', 'order', 'station')}


def parse_registration(body):
    """Validate the coordinator push document and return its canonical form."""
    registration = {
        'visit': text_field(body, 'visit'),
        'number': text_field(body, 'number'),
        'primary': text_field(body, 'primary'),
        'duplicate': text_field(body, 'duplicate'),
        'project': text_field(body, 'project'),
        'keeper': text_field(body, 'keeper'),
    }
    papers = body.get('papers')
    if not isinstance(papers, list) or len(papers) != 2:
        raise ApiError(400, 'invalid_merge_papers')
    registration['papers'] = [_parse_paper(row) for row in papers]
    receipts = body.get('receipts', [])
    if not isinstance(receipts, list):
        raise ApiError(400, 'invalid_merge_receipts')
    parsed_receipts = []
    for row in receipts:
        try:
            parsed_receipts.append(Receipt(**row))
        except (TypeError, ValueError) as error:
            raise ApiError(400, 'invalid_merge_receipt') from error
    registration['receipts'] = [asdict_receipt(receipt) for receipt in parsed_receipts]
    return registration


def asdict_receipt(receipt):
    return {
        'number': receipt.number,
        'receipt': receipt.receipt,
        'station': receipt.station,
        'visit': receipt.visit,
        'order': receipt.order,
        'member': receipt.member,
        'project': receipt.project,
    }


def canonical_document(registration):
    return json.dumps(registration, ensure_ascii=False, sort_keys=True)


def _ensure_common_item(db, visit, project, paper):
    """Make one old paper's common pair eligible at this station.

    The paper's home station already holds the loaded initial order item.  At
    the keeper, the other registration's paper is a foreign sheet; a scaffold
    order/item row keeps the V1 receipt foreign key valid while the receipt
    itself records the paper actually used.
    """
    exists = db.execute(
        '''SELECT 1 FROM order_items
           WHERE visit = ? AND order_id = ? AND member = ? AND project = ?''',
        (visit, paper['order'], paper['member'], project),
    ).fetchone()
    if exists is not None:
        return
    order_exists = db.execute(
        'SELECT 1 FROM orders WHERE visit = ? AND order_id = ?',
        (visit, paper['order']),
    ).fetchone()
    if order_exists is None:
        order_body = json.dumps({
            'visit': visit,
            'order': paper['order'],
            'station': paper['station'],
            'items': [[paper['member'], project]],
        }, ensure_ascii=False, sort_keys=True)
        db.execute(
            'INSERT INTO orders(visit, order_id, body, kind, binding) VALUES (?, ?, ?, ?, NULL)',
            (visit, paper['order'], order_body, 'initial'),
        )
    db.execute(
        '''INSERT INTO order_items(visit, order_id, member, project, position, state)
           VALUES (?, ?, ?, ?, 0, 'ready')''',
        (visit, paper['order'], paper['member'], project),
    )


def register_merge(db, station, body):
    registration = parse_registration(body)
    document = canonical_document(registration)
    with station_write(db):
        existing = db.execute(
            'SELECT document FROM member_merges WHERE visit = ? AND number = ?',
            (registration['visit'], registration['number']),
        ).fetchone()
        if existing is not None:
            if existing['document'] != document:
                # Same merge number/parameters are retried; the verified fact
                # (notably pre-existing common receipts) may have grown while
                # the request was pending.  Reconcile the fixed fact and make
                # sure both keeper eligibility rows exist.
                db.execute(
                    '''UPDATE member_merges
                       SET primary_member = ?, duplicate_member = ?, project = ?,
                           keeper = ?, document = ?
                       WHERE visit = ? AND number = ?''',
                    (registration['primary'], registration['duplicate'],
                     registration['project'], registration['keeper'], document,
                     registration['visit'], registration['number']),
                )
                for paper in registration['papers']:
                    if paper['station'] == station or registration['keeper'] == station:
                        _ensure_common_item(db, registration['visit'], registration['project'], paper)
            return {'state': 'registered', 'visit': registration['visit'],
                    'number': registration['number']}
        other = db.execute(
            'SELECT number FROM member_merges WHERE visit = ?',
            (registration['visit'],),
        ).fetchone()
        if other is not None:
            raise ApiError(409, 'merge_already_registered', number=other['number'])
        db.execute(
            '''INSERT INTO member_merges(
                   visit, number, primary_member, duplicate_member, project, keeper, document
               ) VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (registration['visit'], registration['number'], registration['primary'],
             registration['duplicate'], registration['project'], registration['keeper'], document),
        )
        for paper in registration['papers']:
            if paper['station'] == station or registration['keeper'] == station:
                _ensure_common_item(db, registration['visit'], registration['project'], paper)
    return {'state': 'registered', 'visit': registration['visit'], 'number': registration['number']}


def find_merge(db, visit, member, project):
    """Return the persisted merge row when this named item is the merged common item."""
    return db.execute(
        '''SELECT * FROM member_merges
           WHERE visit = ? AND project = ?
             AND (primary_member = ? OR duplicate_member = ?)''',
        (visit, project, member, member),
    ).fetchone()


def _known_common_receipt(db, row):
    members = (row['primary_member'], row['duplicate_member'])
    local = db.execute(
        '''SELECT 1 FROM receipts
           WHERE visit = ? AND project = ? AND member IN (?, ?) LIMIT 1''',
        (row['visit'], row['project'], *members),
    ).fetchone()
    if local is not None:
        return True
    try:
        registration = json.loads(row['document'])
    except (ValueError, TypeError):
        return False
    return any(
        receipt.get('project') == row['project'] and receipt.get('member') in members
        for receipt in registration.get('receipts', [])
    )


def guard_first_delivery(db, row, station, member, project):
    """Enforce keeper-only, single-award first delivery for a merged common item."""
    if row['keeper'] != station:
        raise ApiError(409, 'no_first_delivery_right', member=member, project=project,
                       reason='merge_keeper_only', keeper=row['keeper'])
    if _known_common_receipt(db, row):
        raise ApiError(409, 'no_first_delivery_right', member=member, project=project,
                       reason='merged_common_already_receipted')
    claim = db.execute(
        'SELECT 1 FROM merge_common_claims WHERE visit = ? AND project = ?',
        (row['visit'], row['project']),
    ).fetchone()
    if claim is not None:
        raise ApiError(409, 'no_first_delivery_right', member=member, project=project,
                       reason='merged_common_already_awarded')


def claim_common(db, row, delivery_number, member, order, station):
    """Atomically claim the one merged common first delivery for this visit/project."""
    try:
        db.execute(
            '''INSERT INTO merge_common_claims(
                   visit, project, merge_number, delivery_number, member, order_id, station
               ) VALUES (?, ?, ?, ?, ?, ?, ?)''',
            (row['visit'], row['project'], row['number'], delivery_number, member, order, station),
        )
    except sqlite3.IntegrityError as error:
        raise ApiError(409, 'no_first_delivery_right', member=member,
                       project=row['project'], reason='merged_common_claimed') from error

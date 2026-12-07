import json
from dataclasses import asdict, dataclass

from station.gateway import StationReplyUnknown
from station.intake import HandoffIdentity
from station.receipts import Receipt
from visit.work_orders import get_initial_order


@dataclass(frozen=True)
class MoveOutcome:
    member: str
    project: str
    state: str
    station: str | None = None
    order: str | None = None
    receipt: Receipt | None = None


def outcome_from_row(row):
    if row['outcome'] is None:
        return MoveOutcome(row['member'], row['project'], 'pending')
    payload = json.loads(row['outcome'])
    if payload['receipt'] is not None:
        payload['receipt'] = Receipt(**payload['receipt'])
    return MoveOutcome(**payload)


def list_move_outcomes(db, visit, number):
    rows = db.execute(
        '''SELECT member, project, outcome FROM move_items
           WHERE visit = ? AND number = ? ORDER BY member, project''',
        (visit, number),
    )
    return [outcome_from_row(row) for row in rows]


def _retained(identity, fact):
    try:
        receipt = Receipt(**fact['receipt'])
    except (KeyError, TypeError):
        return None
    if (receipt.visit, receipt.order, receipt.station, *receipt.key) != (
        identity.visit, identity.origin_order, identity.source, *identity.key,
    ):
        return None
    if not isinstance(receipt.receipt, str) or not receipt.receipt or not isinstance(receipt.number, str) or not receipt.number:
        return None
    return MoveOutcome(*identity.key, 'retained', identity.source, receipt=receipt)


def _advance_item(gateway, original, identity):
    fact = gateway.read_release_result(identity)
    if fact is None:
        gateway.load(identity.source, original)
        fact = gateway.release_item(identity)
    if not isinstance(fact, dict) or fact.get('identity') != asdict(identity):
        return None
    if fact.get('outcome') == 'retained':
        return _retained(identity, fact)
    if fact.get('outcome') != 'released' or 'receipt' not in fact or fact['receipt'] is not None:
        return None
    grant = gateway.read_handoff_order(identity)
    if grant is None:
        grant = gateway.register_handoff_order(identity)
    if not isinstance(grant, dict) or grant.get('identity') != asdict(identity):
        return None
    order = grant.get('order')
    if grant.get('station') != identity.destination or not isinstance(order, str) or not order:
        return None
    return MoveOutcome(*identity.key, 'received', identity.destination, order)


def advance_handover(db, gateway, request):
    outcomes = list_move_outcomes(db, request.visit, request.number)
    pending = [item for item in outcomes if item.state == 'pending']
    if pending:
        original = get_initial_order(db, request.visit, request.origin_order)
        for item in pending:
            identity = HandoffIdentity(request.visit, request.number, original.station,
                                       original.order, request.destination, item.member, item.project)
            try:
                outcome = _advance_item(gateway, original, identity)
            except StationReplyUnknown:
                continue
            if outcome is not None:
                db.execute(
                    '''UPDATE move_items SET outcome = ? WHERE visit = ? AND number = ?
                       AND member = ? AND project = ? AND outcome IS NULL''',
                    (json.dumps(asdict(outcome), ensure_ascii=False), request.visit, request.number,
                     item.member, item.project),
                )
        outcomes = list_move_outcomes(db, request.visit, request.number)
    return {
        'visit': request.visit,
        'number': request.number,
        'outcomes': [asdict(item) for item in outcomes],
        'ready': [
            {'member': item.member, 'project': item.project, 'station': item.station, 'order': item.order}
            for item in outcomes if item.state == 'received'
        ],
    }

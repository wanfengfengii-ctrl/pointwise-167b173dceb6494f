import json
from dataclasses import asdict, dataclass

from station.gateway import ApiError
from station.intake import HandoffIdentity, get_order_item
from station.receipts import Receipt, get_receipt_by_item
from station.store import station_write


@dataclass(frozen=True)
class HandoffFact:
    identity: HandoffIdentity
    outcome: str
    receipt: Receipt | None = None


def _request_key(identity):
    return identity.visit, identity.number, *identity.key


def read_release_result(db, station, identity):
    if identity.source != station or identity.destination == station:
        raise ApiError(422, 'invalid_release_stations', station=station)
    row = db.execute(
        '''SELECT fact FROM release_results
           WHERE visit = ? AND number = ? AND member = ? AND project = ?''',
        _request_key(identity),
    ).fetchone()
    if row is None:
        return None
    document = json.loads(row['fact'])
    if document['identity'] != asdict(identity):
        raise ApiError(409, 'release_number_conflict', number=identity.number)
    receipt = Receipt(**document['receipt']) if document['receipt'] is not None else None
    return HandoffFact(identity, document['outcome'], receipt)


def release_item(db, station, identity):
    with station_write(db):
        previous = read_release_result(db, station, identity)
        if previous is not None:
            return previous
        member, project = identity.key
        item = get_order_item(db, identity.visit, identity.origin_order, member, project)
        if item is None or item['kind'] != 'initial':
            raise ApiError(409, 'not_on_origin_order', member=member, project=project)
        if item['state'] == 'done':
            receipt = get_receipt_by_item(db, identity.visit, member, project)
            if receipt is None or receipt.order != identity.origin_order:
                raise ApiError(409, 'inconsistent_origin_receipt')
            fact = HandoffFact(identity, 'retained', receipt)
        elif item['state'] == 'ready':
            db.execute(
                '''UPDATE order_items SET state = 'released'
                   WHERE visit = ? AND order_id = ? AND member = ? AND project = ?''',
                (identity.visit, identity.origin_order, member, project),
            )
            fact = HandoffFact(identity, 'released')
        else:
            raise ApiError(409, 'already_released', member=member, project=project)
        db.execute(
            'INSERT INTO release_results(visit, number, member, project, fact) VALUES (?, ?, ?, ?, ?)',
            (*_request_key(identity), json.dumps(asdict(fact), ensure_ascii=False)),
        )
        return fact

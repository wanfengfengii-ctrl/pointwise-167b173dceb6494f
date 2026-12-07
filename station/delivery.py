import json

from station.gateway import ApiError
from station.intake import get_order_item
from station.merge import claim_common, find_merge, guard_first_delivery
from station.receipts import Receipt, get_delivery_attempt, save_receipt
from station.store import station_write


class DeliveryRejected(ApiError):
    def __init__(self, code, **details):
        super().__init__(409, code, **details)


def deliver(db, station, visit, order, member, project, number):
    with station_write(db):
        original = get_delivery_attempt(db, number)
        if original is not None:
            if (original.station, original.visit, original.order, *original.key) != (
                station, visit, order, member, project,
            ):
                raise DeliveryRejected('delivery_number_conflict', number=number)
            return original
        merge_row = find_merge(db, visit, member, project)
        if merge_row is not None:
            guard_first_delivery(db, merge_row, station, member, project)
        item = get_order_item(db, visit, order, member, project)
        if item is None or item['state'] != 'ready':
            raise DeliveryRejected('no_first_delivery_right', member=member, project=project)
        if merge_row is not None:
            claim_common(db, merge_row, number, member, order, station)
        receipt_id = json.dumps(['R', station, number], ensure_ascii=False, separators=(',', ':'))
        receipt = Receipt(number, receipt_id, station, visit, order, member, project)
        save_receipt(db, receipt)
        db.execute(
            '''UPDATE order_items SET state = 'done'
               WHERE visit = ? AND order_id = ? AND member = ? AND project = ?''',
            (visit, order, member, project),
        )
        return receipt

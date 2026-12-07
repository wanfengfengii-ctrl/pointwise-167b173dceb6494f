from station.gateway import ApiError, StationReplyUnknown
from station.receipts import Receipt


class ConflictingReceipts(ApiError):
    def __init__(self, visit, member, project):
        super().__init__(409, 'conflicting_receipts', visit=visit, member=member, project=project)


def station_receipts(gateway, station, visit):
    document = gateway.read_receipts(station, visit)
    if not isinstance(document, list):
        raise StationReplyUnknown(station)
    try:
        receipts = [Receipt(**row) for row in document]
    except TypeError as error:
        raise StationReplyUnknown(station) from error
    if any(row.station != station or row.visit != visit for row in receipts):
        raise StationReplyUnknown(station)
    return receipts


def index_receipts(receipts):
    indexed = {}
    for receipt in receipts:
        previous = indexed.get(receipt.key)
        if previous is not None and previous != receipt:
            raise ConflictingReceipts(receipt.visit, *receipt.key)
        indexed[receipt.key] = receipt
    return indexed


def collect_receipts(gateway, visit, stations):
    receipts = [receipt for station in stations for receipt in station_receipts(gateway, station, visit)]
    return index_receipts(receipts)

from dataclasses import dataclass


@dataclass(frozen=True)
class Receipt:
    number: str
    receipt: str
    station: str
    visit: str
    order: str
    member: str
    project: str

    @property
    def key(self):
        return self.member, self.project


RECEIPT_COLUMNS = 'number, receipt, station, visit, order_id AS "order", member, project'


def _receipt(row):
    return Receipt(**dict(row)) if row is not None else None


def get_receipt_by_item(db, visit, member, project):
    row = db.execute(
        f'SELECT {RECEIPT_COLUMNS} FROM receipts WHERE visit = ? AND member = ? AND project = ?',
        (visit, member, project),
    ).fetchone()
    return _receipt(row)


def get_delivery_attempt(db, number):
    row = db.execute(f'SELECT {RECEIPT_COLUMNS} FROM receipts WHERE number = ?', (number,)).fetchone()
    return _receipt(row)


def save_receipt(db, receipt):
    db.execute(
        '''INSERT INTO receipts(number, receipt, station, visit, order_id, member, project)
           VALUES (?, ?, ?, ?, ?, ?, ?)''',
        (receipt.number, receipt.receipt, receipt.station, receipt.visit, receipt.order, *receipt.key),
    )


def list_visit_receipts(db, visit):
    rows = db.execute(
        f'SELECT {RECEIPT_COLUMNS} FROM receipts WHERE visit = ? ORDER BY member, project', (visit,),
    )
    return [_receipt(row) for row in rows]

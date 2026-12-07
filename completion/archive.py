import json
from dataclasses import asdict, dataclass

from station.gateway import ApiError
from station.receipts import Receipt


RECORD_SCHEMA = '''
CREATE TABLE IF NOT EXISTS visit_records (
    number TEXT PRIMARY KEY,
    visit TEXT UNIQUE NOT NULL REFERENCES visits(visit),
    content TEXT NOT NULL
)
'''


@dataclass(frozen=True)
class VisitRecord:
    visit: str
    number: str
    edition: str
    required: tuple[tuple[str, str], ...]
    items: tuple[Receipt, ...]


def _record(row):
    if row is None:
        return None
    data = json.loads(row['content'])
    return VisitRecord(data['visit'], data['number'], data['edition'],
                       tuple(map(tuple, data['required'])), tuple(Receipt(**row) for row in data['items']))


def find_issued_record(db, visit, number):
    number_row = db.execute('SELECT visit FROM visit_records WHERE number = ?', (number,)).fetchone()
    if number_row is not None and number_row['visit'] != visit:
        raise ApiError(409, 'completion_number_conflict', number=number)
    row = db.execute('SELECT content FROM visit_records WHERE visit = ?', (visit,)).fetchone()
    return _record(row)


def store_record(db, record):
    db.execute('INSERT INTO visit_records(number, visit, content) VALUES (?, ?, ?)',
               (record.number, record.visit, json.dumps(asdict(record), ensure_ascii=False)))


def read_visit(db, number):
    row = db.execute('SELECT content FROM visit_records WHERE number = ?', (number,)).fetchone()
    if row is None:
        raise ApiError(404, 'completion_not_found', number=number)
    return _record(row)

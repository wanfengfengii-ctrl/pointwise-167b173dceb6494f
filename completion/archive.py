import json

from station.gateway import ApiError


RECORD_SCHEMA = '''
CREATE TABLE IF NOT EXISTS visit_records (
    number TEXT PRIMARY KEY,
    visit TEXT UNIQUE NOT NULL REFERENCES visits(visit),
    content TEXT NOT NULL
)
'''


def _document(row):
    if row is None:
        return None
    return json.loads(row['content'])


def find_issued_document(db, visit, number):
    """Return the fixed record already signed for this visit/number, if any.

    A completion number bound to another visit is a number conflict, matching
    the V1 behaviour.  The stored document is returned verbatim so merged
    archives (whose ``items`` use credited/other_receipts wrappers) and V1
    archives (whose ``items`` are plain receipts) both read back unchanged.
    """
    number_row = db.execute('SELECT visit FROM visit_records WHERE number = ?', (number,)).fetchone()
    if number_row is not None and number_row['visit'] != visit:
        raise ApiError(409, 'completion_number_conflict', number=number)
    row = db.execute('SELECT content FROM visit_records WHERE visit = ?', (visit,)).fetchone()
    return _document(row)


def store_record_document(db, number, visit, document):
    db.execute('INSERT INTO visit_records(number, visit, content) VALUES (?, ?, ?)',
               (number, visit, json.dumps(document, ensure_ascii=False)))


def read_record_document(db, number):
    row = db.execute('SELECT content FROM visit_records WHERE number = ?', (number,)).fetchone()
    if row is None:
        raise ApiError(404, 'completion_not_found', number=number)
    return _document(row)

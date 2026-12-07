"""Coordinator storage for the one merge allowed per unsealed visit."""
import json
from dataclasses import dataclass


MERGE_SCHEMA = '''
CREATE TABLE IF NOT EXISTS member_merges (
    visit TEXT NOT NULL REFERENCES visits(visit),
    number TEXT NOT NULL,
    primary_member TEXT NOT NULL,
    duplicate_member TEXT NOT NULL,
    keeper TEXT NOT NULL,
    project TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending', 'merged')),
    request TEXT NOT NULL,
    fact TEXT,
    PRIMARY KEY (visit, number),
    UNIQUE (visit)
)
'''


MERGE_FIELDS = ('visit', 'number', 'primary', 'duplicate', 'keeper')


@dataclass(frozen=True)
class MemberMerge:
    visit: str
    number: str
    primary: str
    duplicate: str
    keeper: str
    project: str
    state: str
    request: dict
    fact: dict | None

    def matches(self, fields):
        return (
            self.visit == fields['visit']
            and self.number == fields['number']
            and self.primary == fields['primary']
            and self.duplicate == fields['duplicate']
            and self.keeper == fields['keeper']
        )

    def response(self):
        return {
            'visit': self.visit,
            'number': self.number,
            'primary': self.primary,
            'duplicate': self.duplicate,
            'keeper': self.keeper,
            'state': 'merged',
        }


def _row_to_merge(row):
    if row is None:
        return None
    return MemberMerge(
        visit=row['visit'],
        number=row['number'],
        primary=row['primary_member'],
        duplicate=row['duplicate_member'],
        keeper=row['keeper'],
        project=row['project'],
        state=row['state'],
        request=json.loads(row['request']),
        fact=json.loads(row['fact']) if row['fact'] is not None else None,
    )


def get_merge_by_number(db, visit, number):
    return _row_to_merge(db.execute(
        'SELECT * FROM member_merges WHERE visit = ? AND number = ?',
        (visit, number),
    ).fetchone())


def get_visit_merge(db, visit):
    return _row_to_merge(db.execute(
        'SELECT * FROM member_merges WHERE visit = ?',
        (visit,),
    ).fetchone())


def insert_pending_merge(db, fields, project):
    db.execute(
        '''INSERT INTO member_merges(
               visit, number, primary_member, duplicate_member, keeper,
               project, state, request, fact
           ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, NULL)''',
        (fields['visit'], fields['number'], fields['primary'], fields['duplicate'],
         fields['keeper'], project, json.dumps(fields, ensure_ascii=False, sort_keys=True)),
    )


def insert_merged_merge(db, fields, project, fact):
    db.execute(
        '''INSERT INTO member_merges(
               visit, number, primary_member, duplicate_member, keeper,
               project, state, request, fact
           ) VALUES (?, ?, ?, ?, ?, ?, 'merged', ?, ?)''',
        (fields['visit'], fields['number'], fields['primary'], fields['duplicate'],
         fields['keeper'], project,
         json.dumps(fields, ensure_ascii=False, sort_keys=True),
         json.dumps(fact, ensure_ascii=False)),
    )


def mark_merge_merged(db, visit, number, fact):
    db.execute(
        "UPDATE member_merges SET state = 'merged', fact = ? WHERE visit = ? AND number = ?",
        (json.dumps(fact, ensure_ascii=False), visit, number),
    )


def visit_is_sealed(db, visit):
    return db.execute(
        'SELECT 1 FROM visit_records WHERE visit = ?', (visit,),
    ).fetchone() is not None


def common_move_registered(db, visit, primary, duplicate, project):
    return db.execute(
        '''SELECT number FROM move_items
           WHERE visit = ? AND project = ? AND member IN (?, ?) LIMIT 1''',
        (visit, project, primary, duplicate),
    ).fetchone()


def merge_blocks_target(db, visit, member, project):
    """Return the merge row when a new transfer would touch its common project."""
    merge = get_visit_merge(db, visit)
    if merge is None:
        return None
    if merge.project == project and member in (merge.primary, merge.duplicate):
        return merge
    return None


def find_initial_order_for_item(db, visit, member, project):
    """Locate the published initial order id and station carrying one named item."""
    rows = db.execute(
        'SELECT order_id, station, items FROM initial_orders WHERE visit = ?', (visit,),
    ).fetchall()
    for row in rows:
        items = json.loads(row['items'])
        if [member, project] in items:
            return row['order_id'], row['station']
    return None

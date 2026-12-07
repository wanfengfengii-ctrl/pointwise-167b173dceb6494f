from dataclasses import dataclass


ITEM_SCHEMA = '''
CREATE TABLE IF NOT EXISTS program_items (
    edition TEXT NOT NULL REFERENCES editions(edition),
    project TEXT NOT NULL,
    form TEXT NOT NULL,
    position INTEGER NOT NULL,
    PRIMARY KEY (edition, project)
)
'''


@dataclass(frozen=True)
class ProgramItem:
    project: str
    form: str


def get_item(db, edition, project):
    row = db.execute(
        'SELECT project, form FROM program_items WHERE edition = ? AND project = ?',
        (edition, project),
    ).fetchone()
    return ProgramItem(**dict(row)) if row is not None else None


def list_items(db, edition):
    rows = db.execute(
        'SELECT project, form FROM program_items WHERE edition = ? ORDER BY position',
        (edition,),
    )
    return [ProgramItem(**dict(row)) for row in rows]


def insert_items(db, edition, items):
    db.executemany(
        'INSERT INTO program_items(edition, project, form, position) VALUES (?, ?, ?, ?)',
        [(edition, item.project, item.form, index) for index, item in enumerate(items)],
    )

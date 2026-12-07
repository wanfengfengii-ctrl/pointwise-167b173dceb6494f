from dataclasses import dataclass

from program.catalog import insert_items
from program.stations import insert_station_capabilities


EDITION_SCHEMA = 'CREATE TABLE IF NOT EXISTS editions (edition TEXT PRIMARY KEY)'


@dataclass(frozen=True)
class Edition:
    edition: str


def get_edition(db, edition):
    row = db.execute('SELECT edition FROM editions WHERE edition = ?', (edition,)).fetchone()
    return Edition(row['edition']) if row is not None else None


def register_edition(db, edition, items, stations):
    """Register a complete immutable edition inside the caller's write transaction."""
    if get_edition(db, edition.edition) is not None:
        return False
    db.execute('INSERT INTO editions(edition) VALUES (?)', (edition.edition,))
    insert_items(db, edition.edition, items)
    insert_station_capabilities(db, edition.edition, stations)
    return True

import json
from dataclasses import dataclass


CAPABILITY_SCHEMA = '''
CREATE TABLE IF NOT EXISTS program_stations (
    edition TEXT NOT NULL REFERENCES editions(edition),
    station TEXT NOT NULL,
    forms TEXT NOT NULL,
    PRIMARY KEY (edition, station)
)
'''


@dataclass(frozen=True)
class StationCapabilities:
    station: str
    forms: tuple[str, ...]


def _capabilities(row):
    return StationCapabilities(row['station'], tuple(json.loads(row['forms'])))


def get_station_capabilities(db, edition, station):
    row = db.execute(
        'SELECT station, forms FROM program_stations WHERE edition = ? AND station = ?',
        (edition, station),
    ).fetchone()
    return _capabilities(row) if row is not None else None


def list_station_capabilities(db, edition):
    rows = db.execute(
        'SELECT station, forms FROM program_stations WHERE edition = ? ORDER BY station',
        (edition,),
    )
    return [_capabilities(row) for row in rows]


def insert_station_capabilities(db, edition, stations):
    db.executemany(
        'INSERT INTO program_stations(edition, station, forms) VALUES (?, ?, ?)',
        [(edition, station.station, json.dumps(station.forms)) for station in stations],
    )

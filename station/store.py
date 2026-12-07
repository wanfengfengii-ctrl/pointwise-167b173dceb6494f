import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from station.gateway import ApiError


STATION_SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS site (
        singleton INTEGER PRIMARY KEY CHECK (singleton = 1), station TEXT NOT NULL
    )''',
    '''CREATE TABLE IF NOT EXISTS orders (
        visit TEXT NOT NULL, order_id TEXT NOT NULL, body TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('initial', 'handoff')), binding TEXT,
        PRIMARY KEY (visit, order_id)
    )''',
    '''CREATE TABLE IF NOT EXISTS order_items (
        visit TEXT NOT NULL, order_id TEXT NOT NULL, member TEXT NOT NULL, project TEXT NOT NULL,
        position INTEGER NOT NULL,
        state TEXT NOT NULL CHECK (state IN ('ready', 'done', 'released')),
        PRIMARY KEY (visit, order_id, member, project),
        UNIQUE (visit, member, project),
        FOREIGN KEY (visit, order_id) REFERENCES orders(visit, order_id)
    )''',
    '''CREATE TABLE IF NOT EXISTS receipts (
        number TEXT PRIMARY KEY, receipt TEXT UNIQUE NOT NULL, station TEXT NOT NULL,
        visit TEXT NOT NULL, order_id TEXT NOT NULL, member TEXT NOT NULL, project TEXT NOT NULL,
        UNIQUE (visit, member, project),
        FOREIGN KEY (visit, order_id, member, project)
            REFERENCES order_items(visit, order_id, member, project)
    )''',
    '''CREATE TABLE IF NOT EXISTS release_results (
        visit TEXT NOT NULL, number TEXT NOT NULL, member TEXT NOT NULL, project TEXT NOT NULL,
        fact TEXT NOT NULL,
        PRIMARY KEY (visit, number, member, project)
    )''',
    '''CREATE TABLE IF NOT EXISTS member_merges (
        visit TEXT NOT NULL,
        number TEXT NOT NULL,
        primary_member TEXT NOT NULL,
        duplicate_member TEXT NOT NULL,
        project TEXT NOT NULL,
        keeper TEXT NOT NULL,
        document TEXT NOT NULL,
        PRIMARY KEY (visit, number)
    )''',
    '''CREATE TABLE IF NOT EXISTS merge_common_claims (
        visit TEXT NOT NULL,
        project TEXT NOT NULL,
        merge_number TEXT NOT NULL,
        delivery_number TEXT NOT NULL,
        member TEXT NOT NULL,
        order_id TEXT NOT NULL,
        station TEXT NOT NULL,
        PRIMARY KEY (visit, project)
    )''',
)


def open_database(path):
    db = sqlite3.connect(path, timeout=5, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def open_station_db(path):
    return open_database(path)


@contextmanager
def write_transaction(db):
    db.execute('BEGIN IMMEDIATE')
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


station_write = write_transaction


def initialize_station_db(path, station):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with closing(open_station_db(path)) as db, station_write(db):
        db.execute(STATION_SCHEMA[0])
        identity = db.execute('SELECT station FROM site WHERE singleton = 1').fetchone()
        if identity is not None and identity['station'] != station:
            raise ApiError(409, 'station_identity_conflict', station=identity['station'])
        for statement in STATION_SCHEMA[1:]:
            db.execute(statement)
        if identity is None:
            db.execute('INSERT INTO site(singleton, station) VALUES (1, ?)', (station,))

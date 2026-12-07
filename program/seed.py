import json
from pathlib import Path

from program.catalog import ProgramItem
from program.revisions import Edition, register_edition
from program.stations import StationCapabilities
from station.gateway import ApiError, array_field, text_field
from station.store import write_transaction


SEED_SCHEMA = 'CREATE TABLE IF NOT EXISTS teaching_seed (singleton INTEGER PRIMARY KEY CHECK (singleton = 1))'


def parse_edition(document):
    edition = Edition(text_field(document, 'edition'))
    items = [
        ProgramItem(text_field(item, 'project'), text_field(item, 'form'))
        for item in array_field(document, 'items')
    ]
    stations = []
    for station in array_field(document, 'stations'):
        forms = array_field(station, 'forms')
        if any(not isinstance(form, str) or not form.strip() for form in forms):
            raise ApiError(400, 'invalid_field', field='forms')
        stations.append(StationCapabilities(text_field(station, 'station'), tuple(sorted(set(forms)))))
    if len({item.project for item in items}) != len(items):
        raise ApiError(422, 'duplicate_project')
    if len({station.station for station in stations}) != len(stations):
        raise ApiError(422, 'duplicate_station')
    return edition, items, stations


def load_teaching_seed(path):
    with Path(path).open(encoding='utf-8') as seed:
        return parse_edition(json.load(seed))


def initialize_program(db, path):
    with write_transaction(db):
        if db.execute('SELECT 1 FROM teaching_seed WHERE singleton = 1').fetchone():
            return
        edition, items, stations = load_teaching_seed(path)
        register_edition(db, edition, items, stations)
        db.execute('INSERT INTO teaching_seed(singleton) VALUES (1)')

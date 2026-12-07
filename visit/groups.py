from dataclasses import dataclass

from station.gateway import ApiError, text_field


VISIT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS visits (
    visit TEXT PRIMARY KEY,
    edition TEXT NOT NULL REFERENCES editions(edition)
)
'''
PLACEMENT_SCHEMA = '''
CREATE TABLE IF NOT EXISTS placements (
    visit TEXT NOT NULL REFERENCES visits(visit),
    position INTEGER NOT NULL,
    member TEXT NOT NULL,
    project TEXT NOT NULL,
    station TEXT NOT NULL,
    PRIMARY KEY (visit, member, project),
    UNIQUE (visit, position)
)
'''


@dataclass(frozen=True)
class Placement:
    member: str
    project: str
    station: str

    @property
    def key(self):
        return self.member, self.project


@dataclass(frozen=True)
class VisitPlan:
    visit: str
    edition: str
    placements: tuple[Placement, ...]


def parse_placement(document):
    return Placement(*(text_field(document, field) for field in ('member', 'project', 'station')))


def parse_item_key(value):
    if (not isinstance(value, (tuple, list)) or len(value) != 2
            or any(not isinstance(part, str) or not part.strip() for part in value)):
        raise ApiError(400, 'invalid_item_key')
    return tuple(value)


def save_plan(db, plan):
    db.execute('INSERT INTO visits(visit, edition) VALUES (?, ?)', (plan.visit, plan.edition))
    db.executemany(
        'INSERT INTO placements(visit, position, member, project, station) VALUES (?, ?, ?, ?, ?)',
        [(plan.visit, index, *item.key, item.station) for index, item in enumerate(plan.placements)],
    )


def get_plan(db, visit):
    row = db.execute('SELECT edition FROM visits WHERE visit = ?', (visit,)).fetchone()
    if row is None:
        raise ApiError(404, 'visit_not_found', visit=visit)
    placements = db.execute(
        'SELECT member, project, station FROM placements WHERE visit = ? ORDER BY position', (visit,),
    )
    return VisitPlan(visit, row['edition'], tuple(Placement(**dict(item)) for item in placements))

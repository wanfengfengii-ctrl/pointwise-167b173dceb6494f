from program.catalog import get_item
from program.revisions import get_edition
from program.stations import get_station_capabilities
from station.gateway import ApiError


class IncompatiblePlacement(ApiError):
    def __init__(self, placement, form):
        super().__init__(
            422, 'incompatible_placement', member=placement.member,
            project=placement.project, station=placement.station, form=form,
        )


def check_placement(db, edition, placements):
    if get_edition(db, edition) is None:
        raise ApiError(422, 'unknown_edition', edition=edition)
    for placement in placements:
        item = get_item(db, edition, placement.project)
        if item is None:
            raise ApiError(422, 'unknown_project', edition=edition, project=placement.project)
        capabilities = get_station_capabilities(db, edition, placement.station)
        if capabilities is None or item.form not in capabilities.forms:
            raise IncompatiblePlacement(placement, item.form)

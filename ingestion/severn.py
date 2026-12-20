"""River Severn (England) station registry for the prediction reach.

Scope is the non-tidal main stem, upstream to downstream:

    Montford -> Buildwas -> Bewdley -> Saxons Lode -> Haw Bridge

The tidal Gloucester-Sharpness reach downstream of Haw Bridge is
excluded from prediction.  Identifiers below were verified live on
2026-12-20 against the EA real-time flood-monitoring API, the EA
Hydrology API (which cross-references the NRFA station id), and the
NRFA station-info service.  Thresholds (bankfull / QMED / Q05) are
*not* hard-coded here: they are fetched from NRFA published metadata
by ``ingestion.nrfa`` so provenance travels with the values.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SevernStation:
    key: str                 # stable slug used in datasets
    name: str                # short name, e.g. "Bewdley"
    ea_realtime_id: str      # EA flood-monitoring station notation
    ea_hydrology_guid: str   # EA Hydrology station notation (SUID)
    nrfa_id: int             # NRFA station identifier
    latitude: float
    longitude: float
    upstream_key: str | None  # previous station in the reach, if any
    tidal: bool = False

    @property
    def hydrology_measure(self) -> "dict[str, str]":
        """EA Hydrology measure notations for the daily series we use."""
        guid = self.ea_hydrology_guid
        return {
            "flow_mean_daily": f"{guid}-flow-m-86400-m3s-qualified",
            "flow_max_daily": f"{guid}-flow-max-86400-m3s-qualified",
            "level_max_daily": f"{guid}-level-max-86400-m-qualified",
            "level_min_daily": f"{guid}-level-min-86400-m-qualified",
        }


# Upstream -> downstream.  Coordinates are the EA Hydrology values
# returned 2026-12-20 (they differ in the 4th decimal from the EA
# real-time and NRFA values; the source of each is recorded in samples).
SEVERN_STATIONS: tuple[SevernStation, ...] = (
    SevernStation(
        key="montford", name="Montford", ea_realtime_id="2005",
        ea_hydrology_guid="7237e282-1104-4e3a-bb60-795c90646313",
        nrfa_id=54005, latitude=52.72461, longitude=-2.872127,
        upstream_key=None,
    ),
    SevernStation(
        key="buildwas", name="Buildwas", ea_realtime_id="2134",
        ea_hydrology_guid="57e8d163-310e-4d4c-a0f2-86055cc91da0",
        nrfa_id=54095, latitude=52.636218, longitude=-2.525182,
        upstream_key="montford",
    ),
    SevernStation(
        key="bewdley", name="Bewdley", ea_realtime_id="2001",
        ea_hydrology_guid="8820d897-a09e-4857-8095-5834fee6962f",
        nrfa_id=54001, latitude=52.383072, longitude=-2.321186,
        upstream_key="buildwas",
    ),
    SevernStation(
        key="saxons_lode", name="Saxons Lode", ea_realtime_id="2032",
        ea_hydrology_guid="f120647f-1a02-4597-8ba7-3cd7a1c90635",
        nrfa_id=54032, latitude=52.049581, longitude=-2.200467,
        upstream_key="bewdley",
    ),
    SevernStation(
        key="haw_bridge", name="Haw Bridge", ea_realtime_id="2057",
        ea_hydrology_guid="a1136eb6-a447-4f77-89f6-5cb8d556898c",
        nrfa_id=54057, latitude=51.94917, longitude=-2.227052,
        upstream_key="saxons_lode",
    ),
)

STATIONS_BY_KEY = {station.key: station for station in SEVERN_STATIONS}
STATIONS_BY_NRFA_ID = {station.nrfa_id: station for station in SEVERN_STATIONS}
STATIONS_BY_EA_REALTIME_ID = {
    station.ea_realtime_id: station for station in SEVERN_STATIONS
}

RIVER_NAME = "River Severn"
EA_ATTRIBUTION = (
    "this uses Environment Agency flood and river level data from the "
    "real-time data API (Beta)"
)
EA_OGL_LICENCE = (
    "Open Government Licence v3 "
    "(http://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/); "
    + EA_ATTRIBUTION
)
NRFA_ACKNOWLEDGEMENT = "Acknowledgement: Data from the UK National River Flow Archive"
NRFA_LICENCE_NOTE = (
    "NRFA API terms: no redistribution/download availability without prior "
    "agreement; cache only a limited volume, temporarily (<=30 days), under "
    "data/cache/ (never committed). " + NRFA_ACKNOWLEDGEMENT
)

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from ips.military import US_AIR_FORCE_747S, military_branch

STATIC_DIR = Path(__file__).resolve().parent.parent / 'static'

with open(STATIC_DIR / 'aircraft_types.json') as f:
    aircraft_type_names = json.load(f)


@dataclass
class Aircraft:
    icao: str
    callsign: str | None = None
    lat: float | None = None
    lon: float | None = None
    altitude_ft: int | None = None
    speed_kts: int | None = None
    heading: float | None = None
    aircraft_type: str | None = None
    vertical_rate_fpm: int | None = None
    category: str | None = None
    description: str | None = None
    origin: str | None = None
    destination: str | None = None
    origin_display: str | None = None
    destination_display: str | None = None
    on_ground: bool = False
    major_carrier: str | None = None
    military_branch: str | None = None


class SourceError(Exception):
    """An upstream source failed or sent data that could not be used."""


def parse_aircraft(raw: dict) -> Aircraft:
    """Normalize a raw ADS-B dict (adsb.lol, dump1090, readsb) into an Aircraft."""
    callsign = (raw.get('flight') or '').strip() or None
    alt = raw.get('alt_baro')
    speed = raw.get('gs')
    vr = raw.get('baro_rate')
    if not isinstance(vr, (int, float)):
        # Many light aircraft only report the GPS-derived rate.
        vr = raw.get('geom_rate')
    icao = raw.get('hex', '')
    return Aircraft(
        icao=icao,
        callsign=callsign,
        lat=raw.get('lat'),
        lon=raw.get('lon'),
        altitude_ft=int(alt) if isinstance(alt, (int, float)) else None,
        speed_kts=round(speed) if isinstance(speed, (int, float)) else None,
        heading=raw.get('track'),
        aircraft_type=raw.get('t'),
        # Not the feed's own 'desc', which adsb.lol leaves out and which can
        # differ between aircraft of one type.
        description=US_AIR_FORCE_747S.get(icao.lower())
        or aircraft_type_names.get(raw.get('t')),
        vertical_rate_fpm=int(vr) if isinstance(vr, (int, float)) else None,
        category=raw.get('category'),
        on_ground=alt == 'ground',
        military_branch=military_branch(icao, callsign),
    )


class AircraftSource(ABC):
    @abstractmethod
    def fetch(self) -> list[Aircraft]: ...

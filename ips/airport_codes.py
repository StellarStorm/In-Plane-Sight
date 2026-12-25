from functools import cache

import airportsdata

from ips.geo import distance_nm


@cache
def _airports(code_type: str) -> dict[str, dict]:
    return airportsdata.load(code_type)


def _airport(code: str | None) -> dict | None:
    """An airport by ICAO code, or by FAA location id for US airports that
    have no ICAO code."""
    normalized = (code or '').strip().upper()
    if not normalized:
        return None
    return _airports('ICAO').get(normalized) or _airports('LID').get(normalized)


def airport_icao(code: str | None) -> str | None:
    """The ICAO code for an airport given by ICAO code, FAA location id or,
    failing those, IATA code, as TFMS sends DTW for KDTW and YYZ for CYYZ.
    Unknown codes are kept as given."""
    normalized = (code or '').strip().upper()
    if not normalized:
        return None
    airport = _airport(normalized) or _airports('IATA').get(normalized)
    return (airport or {}).get('icao') or normalized


def airport_display_code(icao: str | None) -> str | None:
    normalized = (icao or '').strip().upper()
    if not normalized:
        return None
    return (_airport(normalized) or {}).get('iata') or normalized


def airport_position(icao: str | None) -> tuple[float, float] | None:
    """Latitude and longitude of an airport, or None if unknown."""
    airport = _airport(icao)
    if not airport:
        return None
    return float(airport['lat']), float(airport['lon'])


def airports_near(lat: float, lon: float, radius_nm: float) -> list[dict]:
    """Airports with an ICAO code within radius_nm of a point."""
    return [
        airport
        for airport in _airports('ICAO').values()
        if distance_nm(lat, lon, airport['lat'], airport['lon']) <= radius_nm
    ]

from urllib.parse import quote

import httpx2

from ips.base import Aircraft, AircraftSource, SourceError, parse_aircraft
from ips.fallback import Cooldown, FallbackSource

_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
}

ADSB_FI_AREA_URL = (
    'https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{radius_nm}'
)
ADSB_LOL_AREA_URL = (
    'https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{radius_nm}'
)
ADSB_LOL_CALLSIGN_URL = 'https://api.adsb.lol/v2/callsign/{callsign}'
ADSB_FI_CALLSIGN_URL = 'https://opendata.adsb.fi/api/v2/callsign/{callsign}'

# Shared by both kinds of lookup, as they use the same primary service.
primary_cooldown = Cooldown()


def parse_payload(payload: object, key: str) -> list[Aircraft]:
    """Aircraft with a position from a readsb-style JSON payload.

    Raises SourceError if the payload does not have the expected shape, so a
    rate-limit page or a changed API is treated as a failure, not an empty sky.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get(key), list):
        raise SourceError(f'unexpected response: no {key!r} list')
    return [
        parse_aircraft(item)
        for item in payload[key]
        if isinstance(item, dict)
        and item.get('lat') is not None
        and item.get('lon') is not None
    ]


def get_json(client: httpx2.Client, url: str) -> object:
    try:
        response = client.get(url)
        response.raise_for_status()
        return response.json()
    except httpx2.HTTPStatusError as error:
        raise SourceError(
            f'{url} failed: {response.status_code} {response.reason_phrase}'
        ) from error
    except httpx2.HTTPError as error:
        raise SourceError(f'{url} failed: {error}') from error
    except ValueError as error:
        raise SourceError(f'{url} failed: response is not JSON') from error


class InternetSource(AircraftSource):
    """Fetches live aircraft data from a free ADS-B service (no API key
    required)."""

    def __init__(self, url: str):
        self._url = url

    def fetch(self) -> list[Aircraft]:
        transport = httpx2.HTTPTransport(retries=3)
        with httpx2.Client(
            timeout=10, headers=_HEADERS, transport=transport
        ) as client:
            return parse_payload(get_json(client, self._url), 'ac')


def area_source(lat: float, lon: float, radius_nm: int) -> AircraftSource:
    """Aircraft within radius_nm of a point."""
    return FallbackSource(
        InternetSource(
            ADSB_FI_AREA_URL.format(lat=lat, lon=lon, radius_nm=radius_nm)
        ),
        InternetSource(
            ADSB_LOL_AREA_URL.format(lat=lat, lon=lon, radius_nm=radius_nm)
        ),
        primary_cooldown,
    )


def lookup_callsign(callsign: str) -> list[Aircraft]:
    """Aircraft anywhere in the world using this callsign."""
    callsign = quote(callsign)
    return FallbackSource(
        InternetSource(ADSB_FI_CALLSIGN_URL.format(callsign=callsign)),
        InternetSource(ADSB_LOL_CALLSIGN_URL.format(callsign=callsign)),
        primary_cooldown,
    ).fetch()

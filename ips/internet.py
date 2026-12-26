import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from threading import Lock
from typing import TYPE_CHECKING
from urllib.parse import quote

import httpx2

from ips.base import Aircraft, AircraftSource, SourceError, parse_aircraft
from ips.fallback import Cooldown, FallbackSource
from ips.logging_config import get_logger

if TYPE_CHECKING:
    from config import ApiKeysConfig

logger = get_logger(__name__)

_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0'
}

# adsb.fi refuses more than one request a second.
REQUEST_GAP_SECONDS = 1


@dataclass(frozen=True)
class Service:
    """A free ADS-B service that answers with readsb-style JSON."""

    area_url: str
    callsign_url: str
    # Its setting in the [api_keys] config section, if it takes a key.
    key_setting: str | None = None


# By the names used in the internet_services setting.
SERVICES = {
    'adsb.fi': Service(
        'https://opendata.adsb.fi/api/v3/lat/{lat}/lon/{lon}/dist/{radius_nm}',
        'https://opendata.adsb.fi/api/v2/callsign/{callsign}',
    ),
    'adsb.lol': Service(
        'https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{radius_nm}',
        'https://api.adsb.lol/v2/callsign/{callsign}',
        'adsb_lol',
    ),
}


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


class RequestGap:
    """Sends a service one request at a time, with a gap between them."""

    def __init__(self):
        self._lock = Lock()
        self._ended_at = 0.0

    @contextmanager
    def wait_turn(self) -> Iterator[None]:
        with self._lock:
            next_at = self._ended_at + REQUEST_GAP_SECONDS
            time.sleep(max(0, next_at - time.monotonic()))
            try:
                yield
            finally:
                # Timed from the end, as requests that start a second apart
                # can still arrive closer together than that.
                self._ended_at = time.monotonic()


class InternetSource(AircraftSource):
    """Fetches live aircraft data from a free ADS-B service. Sources that use
    the same service should share a RequestGap."""

    def __init__(
        self, url: str, api_key: str = '', gap: RequestGap | None = None
    ):
        self._url = url
        self._gap = gap or RequestGap()
        self._key_note = (
            f'API key ending in {api_key[-4:]}' if api_key else 'no API key'
        )
        self._headers = _HEADERS | ({'x-api-key': api_key} if api_key else {})

    def fetch(self) -> list[Aircraft]:
        transport = httpx2.HTTPTransport(retries=3)
        with (
            self._gap.wait_turn(),
            httpx2.Client(
                timeout=10, headers=self._headers, transport=transport
            ) as client,
        ):
            logger.debug(
                f'Requesting {httpx2.URL(self._url).host} with {self._key_note}'
            )
            return parse_payload(get_json(client, self._url), 'ac')


class InternetServices:
    """Looks aircraft up on the named services. The first is used unless it is
    failing, then the next, and so on."""

    def __init__(self, names: list[str], api_keys: 'ApiKeysConfig'):
        primary, *fallbacks = names
        logger.info(
            f'Internet services: primary {primary}, '
            f'fallback {", then ".join(fallbacks) or "none"}'
        )
        self._services = [SERVICES[name] for name in names]
        self._keys = [
            getattr(api_keys, service.key_setting).get_secret_value()
            if service.key_setting
            else ''
            for service in self._services
        ]
        # Shared by both kinds of lookup, as they use the same services.
        self._cooldowns = [Cooldown() for _ in names]
        self._gaps = [RequestGap() for _ in names]

    def area_source(
        self, lat: float, lon: float, radius_nm: int
    ) -> AircraftSource:
        """Aircraft within radius_nm of a point."""
        return self._in_order(
            [
                service.area_url.format(lat=lat, lon=lon, radius_nm=radius_nm)
                for service in self._services
            ]
        )

    def lookup_callsign(self, callsign: str) -> list[Aircraft]:
        """Aircraft anywhere in the world using this callsign."""
        return self._in_order(
            [
                service.callsign_url.format(callsign=quote(callsign))
                for service in self._services
            ]
        ).fetch()

    def _in_order(self, urls: list[str]) -> AircraftSource:
        sources = [
            InternetSource(url, key, gap)
            for url, key, gap in zip(urls, self._keys, self._gaps, strict=True)
        ]
        steps = list(zip(sources, self._cooldowns, strict=True))
        source, _ = steps.pop()
        for earlier, cooldown in reversed(steps):
            source = FallbackSource(earlier, source, cooldown)
        return source

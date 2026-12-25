import httpx2

from sources.base import Aircraft, AircraftSource
from sources.internet import get_json, parse_payload


class LocalSource(AircraftSource):
    """Fetches aircraft data from a local dump1090/readsb JSON endpoint."""

    def __init__(self, url: str):
        self._url = url

    def fetch(self) -> list[Aircraft]:
        with httpx2.Client(timeout=5) as client:
            payload = get_json(client, self._url)
        return parse_payload(payload, 'aircraft')

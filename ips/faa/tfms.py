"""What the consumers of the FAA's TFMS Flight Data feed have in common."""

import re
import time
from collections.abc import Callable, Mapping
from functools import lru_cache
from threading import Lock
from typing import NamedTuple

from ips.callsigns import normalize_callsign

# Each flight in a TFMS Flight Data message starts with a tag such as
# <fdm:fltdMessage acid="RPA4436" airline="RPA" major="AAL" ...>. The feed
# cannot be filtered, so reading just the tags avoids parsing tens of
# megabytes of XML a minute.
FLIGHT_TAG = re.compile(r'<(?:\w+:)?fltdMessage\s([^>]*)>')
ATTRIBUTE = re.compile(r'\b(\w+)="([^"]*)"')


class TfmsFlight(NamedTuple):
    callsign: str
    attributes: dict[str, str]
    # The XML between this flight's tag and the next one's.
    body: str


# Each consumer of the feed parses the same message in turn.
@lru_cache(maxsize=1)
def parse_flights(payload: str | bytes) -> list[TfmsFlight]:
    """Each flight in a TFMS Flight Data message that has a callsign."""
    if isinstance(payload, bytes):
        payload = payload.decode('utf-8', 'replace')
    tags = list(FLIGHT_TAG.finditer(payload))
    ends = [tag.start() for tag in tags[1:]] + [len(payload)]
    flights = []
    for tag, end in zip(tags, ends, strict=True):
        attributes = dict(ATTRIBUTE.findall(tag.group(1)))
        # Like the route feed, leave out flights the FAA marks sensitive.
        # Everything seen so far is "A".
        if attributes.get('sensitivity', 'A') != 'A':
            continue
        callsign = normalize_callsign(attributes.get('acid'))
        if callsign:
            flights.append(
                TfmsFlight(callsign, attributes, payload[tag.end() : end])
            )
    return flights


class CallsignIndex[T]:
    """Values by callsign from the TFMS feed, such as each flight's major
    carrier.

    parse(payload) gives (callsign, value) pairs from a message. A value is
    dropped ttl_seconds after the feed last reported it. While two flights
    with the same callsign report different values, neither is shown, since
    there is no telling which is right.
    """

    def __init__(
        self,
        parse: Callable[[str | bytes], list[tuple[str, T]]],
        ttl_seconds: int,
        clock=time.time,
    ):
        self._parse = parse
        self._ttl_seconds = ttl_seconds
        self._clock = clock
        self._lock = Lock()
        # callsign -> {value: when TFMS last reported it}
        self._values: dict[str, dict[T, float]] = {}

    def __len__(self) -> int:
        with self._lock:
            return len(self._values)

    def handle_message(
        self, payload: str | bytes, headers: Mapping[str, object]
    ) -> None:
        now = self._clock()
        with self._lock:
            for callsign, value in self._parse(payload):
                self._values.setdefault(callsign, {})[value] = now

    def expire(self) -> None:
        """Drop values TFMS has not reported for ttl_seconds."""
        cutoff = self._clock() - self._ttl_seconds
        with self._lock:
            for callsign, reports in list(self._values.items()):
                current = {v: at for v, at in reports.items() if at > cutoff}
                if current:
                    self._values[callsign] = current
                else:
                    self._values.pop(callsign)

    def lookup_many(self, callsigns: list[str | None]) -> dict[str, T]:
        """Value by callsign, for callsigns TFMS knows unambiguously."""
        cutoff = self._clock() - self._ttl_seconds
        results = {}
        with self._lock:
            for callsign in callsigns:
                callsign = normalize_callsign(callsign)
                current = [
                    value
                    for value, at in self._values.get(callsign, {}).items()
                    if at > cutoff
                ]
                if len(current) == 1:
                    results[callsign] = current[0]
        return results

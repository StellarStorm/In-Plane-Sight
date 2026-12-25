"""What the consumers of the FAA's TFMS Flight Data feed have in common."""

import re
import time
from collections.abc import Callable, Iterator, Mapping
from threading import Lock
from typing import NamedTuple

from sources.callsigns import normalize_callsign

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


def parse_flights(payload: str | bytes) -> Iterator[TfmsFlight]:
    """Each flight in a TFMS Flight Data message that has a callsign."""
    if isinstance(payload, bytes):
        payload = payload.decode('utf-8', 'replace')
    tags = list(FLIGHT_TAG.finditer(payload))
    ends = [tag.start() for tag in tags[1:]] + [len(payload)]
    for tag, end in zip(tags, ends, strict=True):
        attributes = dict(ATTRIBUTE.findall(tag.group(1)))
        # Like the route feed, leave out flights the FAA marks sensitive.
        # Everything seen so far is "A".
        if attributes.get('sensitivity', 'A') != 'A':
            continue
        callsign = normalize_callsign(attributes.get('acid'))
        if callsign:
            yield TfmsFlight(callsign, attributes, payload[tag.end() : end])


class CallsignIndex[T]:
    """Values by callsign from the TFMS feed, such as each flight's major
    carrier.

    parse(payload) gives (callsign, value) pairs from a message. A value is
    dropped ttl_seconds after the feed last reported it. While two flights
    with the same callsign report different values, neither is shown, since
    there is no telling which is right.
    """

    CLEANUP_INTERVAL_SECONDS = 60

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
        self._last_cleanup_at = clock()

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

    def expire(self) -> int:
        """Drop values TFMS has not reported for ttl_seconds. Scans at most
        once a minute, and returns how many callsigns were dropped."""
        now = self._clock()
        if now - self._last_cleanup_at < self.CLEANUP_INTERVAL_SECONDS:
            return 0
        cutoff = now - self._ttl_seconds
        dropped = 0
        with self._lock:
            for callsign in list(self._values):
                reports = self._values[callsign]
                for value in [v for v, at in reports.items() if at <= cutoff]:
                    del reports[value]
                if not reports:
                    del self._values[callsign]
                    dropped += 1
            self._last_cleanup_at = now
        return dropped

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

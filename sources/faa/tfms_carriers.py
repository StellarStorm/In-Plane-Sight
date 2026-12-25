import time

from sources.faa.tfms import CallsignIndex, parse_flights


def parse_major_carriers(payload: str | bytes) -> list[tuple[str, str]]:
    """(callsign, major carrier) for each flight in a TFMS Flight Data
    message. The major carrier is the airline a flight flies for, such as AAL
    for a Republic Airways flight sold as American Eagle."""
    carriers = []
    for flight in parse_flights(payload):
        major = flight.attributes.get('major', '').strip().upper()
        if major:
            carriers.append((flight.callsign, major))
    return carriers


class MajorCarrierIndex(CallsignIndex[str]):
    """Major carrier by callsign. TFMS sends updates for each airborne flight
    every few minutes, so an hour without one means the flight is over."""

    def __init__(self, ttl_seconds: int = 60 * 60, clock=time.time):
        super().__init__(parse_major_carriers, ttl_seconds, clock)

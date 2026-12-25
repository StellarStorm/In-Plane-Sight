import time

from sources.airport_codes import airport_icao
from sources.faa.tfms import CallsignIndex, parse_flights

# Airborne flights get a position update about once a minute, and 99% of
# gaps between them are under five minutes.
ROUTE_TTL_SECONDS = 10 * 60


def parse_routes(payload: str | bytes) -> list[tuple[str, tuple[str, str]]]:
    """(callsign, (origin, destination)) for each position update in a TFMS
    Flight Data message.

    Only position updates are used: other messages also describe a flight's
    earlier or later legs under the same flight number, such as SWA2417 from
    Houston to Birmingham and then on to Las Vegas.
    """
    routes = []
    for flight in parse_flights(payload):
        if flight.attributes.get('msgType') != 'trackInformation':
            continue
        origin = airport_icao(flight.attributes.get('depArpt'))
        destination = airport_icao(flight.attributes.get('arrArpt'))
        if origin and destination:
            routes.append((flight.callsign, (origin, destination)))
    return routes


class TfmsRouteIndex(CallsignIndex[tuple[str, str]]):
    """Routes of airborne flights by callsign, for flights the FDPS route
    feed has no route for."""

    def __init__(self, ttl_seconds: int = ROUTE_TTL_SECONDS, clock=time.time):
        super().__init__(parse_routes, ttl_seconds, clock)

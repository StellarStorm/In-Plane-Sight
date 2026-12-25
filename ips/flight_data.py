"""What the FAA feeds and saved routes know about each flight."""

from dataclasses import replace

from ips.airport_codes import airport_display_code, airport_position
from ips.base import Aircraft
from ips.callsigns import normalize_callsign
from ips.faa.fdps_routes import RouteIndex
from ips.faa.tfms_carriers import MajorCarrierIndex
from ips.faa.tfms_departures import DepartureIndex
from ips.faa.tfms_routes import TfmsRouteIndex
from ips.geo import distance_nm
from ips.tracked_routes import TrackedRoutes


class FlightData:
    """Adds routes, airlines and departure times to flights. The indexes stay
    empty, and add nothing, while their feed is turned off."""

    def __init__(
        self,
        saved_routes: TrackedRoutes,
        route_ttl_seconds: int,
        routes_enabled: bool,
    ):
        self.saved_routes = saved_routes
        self.routes_enabled = routes_enabled
        self.fdps_routes = RouteIndex(
            ttl_seconds=route_ttl_seconds, on_finished=self.forget_saved_route
        )
        self.tfms_routes = TfmsRouteIndex()
        self.carriers = MajorCarrierIndex()
        self.departures = DepartureIndex()

    def enrich(self, aircraft: list[Aircraft]) -> list[Aircraft]:
        """Fill in each flight's route and the airline it flies for."""
        callsigns = [normalize_callsign(item.callsign) for item in aircraft]
        routes = self.tfms_routes.lookup_many(callsigns)
        # FDPS has the filed route, so it wins when the two disagree.
        routes.update(self.fdps_routes.lookup_many(callsigns))
        carriers = self.carriers.lookup_many(callsigns)
        return [
            replace(
                with_route(item, *routes.get(callsign, (None, None))),
                major_carrier=carriers.get(callsign),
            )
            for item, callsign in zip(aircraft, callsigns, strict=True)
        ]

    def enrich_tracked(self, aircraft: Aircraft, callsign: str) -> Aircraft:
        """Like enrich, but remembers the route for after a restart."""
        [aircraft] = self.enrich([aircraft])
        if aircraft.origin and aircraft.destination:
            self.saved_routes.remember(
                callsign, aircraft.icao, aircraft.origin, aircraft.destination
            )
        return self._with_saved_route(aircraft, callsign)

    def destination_position(
        self, aircraft: Aircraft
    ) -> tuple[float, float] | None:
        [enriched] = self.enrich([aircraft])
        enriched = self._with_saved_route(enriched, aircraft.callsign)
        return airport_position(enriched.destination)

    def forget_saved_route(
        self,
        callsign: str,
        origin: str | None = None,
        destination: str | None = None,
    ) -> None:
        self.saved_routes.forget(callsign, origin, destination)

    def departure(self, callsign: str) -> dict | None:
        """When the flight takes off, for a flight ADS-B has not seen yet."""
        departure = self.departures.lookup(callsign)
        if departure is None:
            return None
        return {
            'time': departure.time,
            'kind': departure.kind,
            'origin': departure.origin,
            'destination': departure.destination,
            'origin_display': airport_display_code(departure.origin),
            'destination_display': airport_display_code(departure.destination),
        }

    def _with_saved_route(
        self, aircraft: Aircraft, callsign: str | None
    ) -> Aircraft:
        """Fall back to the route saved while tracking when the FAA has none."""
        if not self.routes_enabled or aircraft.destination:
            return aircraft
        saved = self.saved_routes.get(callsign or '', aircraft.icao)
        return with_route(aircraft, *saved) if saved else aircraft


def with_route(
    aircraft: Aircraft, origin: str | None, destination: str | None
) -> Aircraft:
    return replace(
        aircraft,
        origin=origin,
        destination=destination,
        origin_display=airport_display_code(origin),
        destination_display=airport_display_code(destination),
    )


def route_progress(
    aircraft: Aircraft,
    origin: tuple[float, float] | None,
    destination: tuple[float, float] | None,
    status: str,
) -> float | None:
    """How far along its route the flight is, from 0 to 1, or None."""
    if origin is None or destination is None:
        return None
    if status == 'arrived':
        return 1.0
    if aircraft.lat is None:
        return None
    # Flown over flown plus remaining, rather than over the direct route, so
    # a detour or hold never pushes it past the end.
    flown = distance_nm(*origin, aircraft.lat, aircraft.lon)
    remaining = distance_nm(aircraft.lat, aircraft.lon, *destination)
    if flown + remaining == 0:
        return None
    return flown / (flown + remaining)

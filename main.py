import asyncio
import logging
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config import FEED_PURPOSES, Config, ConfigError
from ips.airport_codes import airport_position
from ips.base import Aircraft, AircraftSource, SourceError
from ips.cache import CachedSource
from ips.faa.feed_subscriber import (
    FeedConsumers,
    FeedSubscriber,
    solace_available,
)
from ips.flight_data import FlightData, route_progress
from ips.geo import distance_nm
from ips.internet import area_source, lookup_callsign
from ips.local import LocalSource
from ips.logging_config import get_logger
from ips.tracked_routes import TrackedRoutes
from ips.tracking import FlightTracker

# Settings the browser pages may see. Never include anything from `swift` or
# `tfms`.
PUBLIC_CONFIG_FIELDS = {
    'lat',
    'lon',
    'radius_nm',
    'refresh_seconds',
    'time_format',
    'font_thickness',
    'aircraft_type_format',
    'flicker_enabled',
    'flicker_strength',
}
# Files are found next to this one, so the app can start from any folder.
BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / 'static'
TEMPLATE_DIR = BASE_DIR / 'templates'
AIRLINE_ICON_DIR = STATIC_DIR / 'airline-icons'
DATA_DIR = BASE_DIR / '.in-plane-sight'


def build_source(config: Config) -> AircraftSource:
    if config.source == 'local':
        base = LocalSource(config.local_url)
    else:
        base = area_source(config.lat, config.lon, config.radius_nm)
    return CachedSource(base, ttl_seconds=config.refresh_seconds)


try:
    config = Config.load()
except ConfigError as error:
    raise SystemExit(f'Configuration error. {error}') from None
# Every app logger follows this unless it was given its own level.
logging.getLogger().setLevel(config.log_level)
source = build_source(config)
logger = get_logger(__name__)


def feed_available(section: str) -> bool:
    if getattr(config, section) is None:
        return False
    if not solace_available():
        logger.error(
            f'{FEED_PURPOSES[section]} is turned off: the [{section}] section '
            'is set but the solace package is not installed. Run '
            '`uv sync --extra swift`.'
        )
        return False
    return True


# The optional FAA feeds that are set up.
feeds = {section for section in FEED_PURPOSES if feed_available(section)}
route_ttl_seconds = round(
    (config.swift.route_ttl_hours if config.swift else 20) * 60 * 60
)
flight_data = FlightData(
    TrackedRoutes(DATA_DIR / 'tracked-routes.json', route_ttl_seconds),
    route_ttl_seconds,
    routes_enabled=bool(feeds),
)

# Tracked flights are looked up on adsb.fi/adsb.lol even with a local
# receiver, which only sees nearby aircraft.
tracker = FlightTracker(
    lookup_callsign,
    refresh_seconds=config.refresh_seconds,
    lost_seconds=config.tracking.lost_minutes * 60,
    arrived_seconds=config.tracking.arrived_minutes * 60,
    max_seconds=config.tracking.max_hours * 60 * 60,
    destination=flight_data.destination_position,
    on_arrived=flight_data.forget_saved_route,
)


async def advance_tracking() -> None:
    """Keep recording the tracked flight while no page is open."""
    while True:
        await asyncio.sleep(1)
        try:
            await asyncio.to_thread(tracker.state)
        except Exception:
            logger.exception('Tracking update failed')


@asynccontextmanager
async def lifespan(app: FastAPI):
    subscribers = []
    if 'swift' in feeds:
        subscribers.append(
            FeedSubscriber(
                config.swift, flight_data.fdps_routes, config.log_level
            )
        )
    if 'tfms' in feeds:
        subscribers.append(
            FeedSubscriber(
                config.tfms,
                FeedConsumers(
                    flight_data.carriers,
                    flight_data.departures,
                    flight_data.tfms_routes,
                ),
                config.log_level,
                name='TFMS',
            )
        )
    for subscriber in subscribers:
        subscriber.start()
    tracking_task = asyncio.create_task(advance_tracking())
    try:
        yield
    finally:
        tracking_task.cancel()
        for subscriber in subscribers:
            subscriber.stop()


app = FastAPI(lifespan=lifespan)
app.mount('/static', StaticFiles(directory=STATIC_DIR), name='static')


@app.middleware('http')
async def revalidate(request: Request, call_next):
    # Without this, browsers may reuse a cached script from before an update
    # alongside a newer page, which breaks the page.
    response = await call_next(request)
    response.headers.setdefault('Cache-Control', 'no-cache')
    return response


@app.get('/')
def board_view():
    return FileResponse(TEMPLATE_DIR / 'board.html')


@app.get('/list')
def list_view():
    return FileResponse(TEMPLATE_DIR / 'list.html')


@app.get('/map')
def map_view():
    return FileResponse(TEMPLATE_DIR / 'map.html')


@app.get('/track')
def track_view():
    return FileResponse(TEMPLATE_DIR / 'track.html')


@app.get('/config')
def get_config():
    return {
        **config.model_dump(include=PUBLIC_CONFIG_FIELDS),
        'route_enrichment_enabled': flight_data.routes_enabled,
    }


@app.get('/airline-icons')
def get_airline_icons():
    return sorted(path.stem for path in AIRLINE_ICON_DIR.glob('*.json'))


@app.get('/aircraft')
def get_aircraft():
    try:
        aircraft = source.fetch()
    except SourceError as error:
        logger.warning(f'Aircraft data unavailable: {error}')
        return JSONResponse(
            {'error': 'Aircraft data is unavailable'}, status_code=503
        )
    # The board shows aircraft flying overhead, not traffic at the airport.
    aircraft = flight_data.enrich(
        [item for item in aircraft if not item.on_ground]
    )
    if 'swift' in feeds:
        with_routes = sum(1 for item in aircraft if item.origin)
        with_callsigns = sum(1 for item in aircraft if item.callsign)
        logger.debug(
            f'Routes known for {with_routes} of {with_callsigns} aircraft '
            f'with callsigns ({len(flight_data.fdps_routes)} stored)'
        )
    return [
        overhead_response(item)
        for item in sorted(aircraft, key=distance_from_home)
    ]


def distance_from_home(aircraft: Aircraft) -> float:
    return distance_nm(config.lat, config.lon, aircraft.lat, aircraft.lon)


def overhead_response(aircraft: Aircraft) -> dict:
    """An overhead aircraft for the views, with how far away it is and how
    far along its route."""
    return {
        **asdict(aircraft),
        'distance_nm': distance_from_home(aircraft),
        'progress': route_progress(
            aircraft,
            airport_position(aircraft.origin),
            airport_position(aircraft.destination),
            'airborne',
        ),
    }


class TrackRequest(BaseModel):
    flight: str = Field(min_length=1, max_length=20)


@app.get('/tracking')
def get_tracking(
    path_id: str | None = None,
    path_from: Annotated[int | None, Query(ge=0)] = None,
):
    return tracking_response(tracker.state(path_id, path_from))


@app.post('/tracking')
def start_tracking(request: TrackRequest):
    try:
        state = tracker.start(request.flight)
    except ValueError as error:
        return JSONResponse({'error': str(error)}, status_code=400)
    return tracking_response(state)


@app.delete('/tracking')
def stop_tracking():
    tracker.stop()
    return {'tracking': False}


def tracking_response(state: dict | None) -> dict:
    """The tracked flight with its route, for the board, map and /track."""
    if state is None:
        return {'tracking': False}
    response = {'tracking': True, **state}
    if state['status'] == 'waiting':
        response['departure'] = flight_data.departure(state['callsign'])
    if state['aircraft'] is not None:
        aircraft = flight_data.enrich_tracked(
            Aircraft(**state['aircraft']), state['callsign']
        )
        response['aircraft'] = asdict(aircraft)
        response['distance_nm'] = distance_from_home(aircraft)
        response['origin_position'] = airport_position(aircraft.origin)
        response['destination_position'] = airport_position(
            aircraft.destination
        )
        response['progress'] = route_progress(
            aircraft,
            response['origin_position'],
            response['destination_position'],
            state['status'],
        )
    return response


@app.get('/favicon.ico')
def favicon():
    return Response(status_code=204)


if __name__ == '__main__':
    import uvicorn

    # Pass the app object, not 'main:app': the string form makes uvicorn import
    # this file a second time, which loads the config (and logs warnings) twice.
    uvicorn.run(
        app,
        host=config.host,
        port=config.port,
        reload=False,
        log_level=config.log_level.lower(),
        access_log=False,
    )

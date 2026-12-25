import os
from pathlib import Path

# Isolate the tests from the developer's own config.toml and IPS_* variables.
# This must happen before `main` is imported, since it loads the config.
for name in list(os.environ):
    if name.upper().startswith('IPS_'):
        del os.environ[name]
os.environ['IN_PLANE_SIGHT_CONFIG'] = str(
    Path(__file__).resolve().parent / 'no-such-config.toml'
)

import pytest

import main
from ips.flight_data import FlightData
from ips.tracked_routes import TrackedRoutes


@pytest.fixture(autouse=True)
def flight_data(tmp_path, monkeypatch):
    """Empty flight data for each test, away from the real saved routes in
    .in-plane-sight."""
    fresh = FlightData(
        TrackedRoutes(tmp_path / 'tracked-routes.json', ttl_seconds=3600),
        route_ttl_seconds=3600,
        routes_enabled=True,
    )
    # Swapped in place because the tracker keeps hold of main.flight_data.
    for name, value in vars(fresh).items():
        monkeypatch.setattr(main.flight_data, name, value)
    return main.flight_data


@pytest.fixture
def tracked_routes(flight_data):
    return flight_data.saved_routes

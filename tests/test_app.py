import logging
import os
import subprocess
import sys
from threading import Event

import pytest
from fastapi.testclient import TestClient

import config as config_module
import main
from config import Config, ConfigError
from ips import logging_config
from ips.base import Aircraft, AircraftSource, SourceError


def make_aircraft(icao: str, on_ground: bool = False) -> Aircraft:
    return Aircraft(icao=icao, lat=39.95, lon=-75.16, on_ground=on_ground)


class FixedSource(AircraftSource):
    def __init__(self, aircraft: list[Aircraft]):
        self._aircraft = aircraft

    def fetch(self) -> list[Aircraft]:
        return self._aircraft


class DownSource(AircraftSource):
    def fetch(self) -> list[Aircraft]:
        raise SourceError('both services are down')


@pytest.fixture
def client():
    return TestClient(main.app, base_url='http://localhost')


def test_aircraft_outage_is_an_error_not_an_empty_sky(client, monkeypatch):
    monkeypatch.setattr(main, 'source', DownSource())
    response = client.get('/aircraft')
    assert response.status_code == 503
    assert 'error' in response.json()


def test_aircraft_on_the_ground_are_left_out(client, monkeypatch):
    monkeypatch.setattr(
        main,
        'source',
        FixedSource([make_aircraft('air'), make_aircraft('gnd', True)]),
    )
    response = client.get('/aircraft')
    assert [item['icao'] for item in response.json()] == ['air']


def test_overhead_aircraft_are_sent_nearest_first(client, monkeypatch):
    home = main.config
    far = Aircraft('far', lat=home.lat + 1, lon=home.lon)
    near = Aircraft('near', lat=home.lat, lon=home.lon)
    monkeypatch.setattr(main, 'source', FixedSource([far, near]))
    aircraft = client.get('/aircraft').json()
    assert [item['icao'] for item in aircraft] == ['near', 'far']
    assert aircraft[0]['distance_nm'] == 0
    assert aircraft[1]['distance_nm'] == pytest.approx(60, abs=0.1)


def test_config_only_exposes_public_settings(client, flight_data):
    flight_data.routes_enabled = False
    body = client.get('/config').json()
    assert set(body) == main.PUBLIC_CONFIG_FIELDS | {'route_enrichment_enabled'}
    assert body['route_enrichment_enabled'] is False


def test_setting_up_a_feed_turns_route_data_on(tmp_path):
    pytest.importorskip('solace')
    config_file = tmp_path / 'config.toml'
    config_file.write_text(
        '[tfms]\nqueue = "q"\nusername = "u"\npassword = "p"\n'
    )
    # A new process, as main.py sets up the feeds when it is imported. It only
    # connects to them when the server starts.
    result = subprocess.run(
        [
            sys.executable,
            '-c',
            'import main; print(main.feeds, main.flight_data.routes_enabled)',
        ],
        cwd=main.BASE_DIR,
        env=os.environ | {'IN_PLANE_SIGHT_CONFIG': str(config_file)},
        check=True,
        capture_output=True,
        text=True,
    )
    assert result.stdout.strip() == "{'tfms'} True"


def test_server_keeps_the_tracked_flight_updated(monkeypatch):
    updated = Event()

    class FakeTracker:
        def update(self):
            updated.set()

    monkeypatch.setattr(main, 'tracker', FakeTracker())
    with TestClient(main.app):
        assert updated.wait(5)


def test_static_files_do_not_depend_on_the_working_directory(
    client, monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    assert client.get('/').status_code == 200
    assert client.get('/static/common.js').status_code == 200
    assert client.get('/airline-icons').json()


def test_browsers_revalidate_pages_and_scripts(client):
    for path in ('/', '/static/common.js'):
        assert client.get(path).headers['cache-control'] == 'no-cache'


def test_misspelled_environment_variable_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setenv('IPS_RADIUS', '30')
    with pytest.raises(ConfigError, match='IPS_RADIUS'):
        Config.load(tmp_path / 'missing.toml')


@pytest.mark.parametrize(
    'name',
    [
        'IPS_RADIUS_NM',
        'IPS_TRACKING_LOST_MINUTES',
        'IPS_SWIFT_CA_DIR',
        'IPS_SWIFT_PASSWORD',
    ],
)
def test_known_environment_variables_are_accepted(name):
    assert config_module.unknown_env_vars({name: 'x'}) == []


def test_module_loggers_follow_the_configured_level():
    # main.py sets the root level from log_level when it is imported.
    root = logging.getLogger()
    assert root.level == logging.getLevelName(main.config.log_level)
    assert logging_config.get_logger('tests.module').getEffectiveLevel() == (
        root.level
    )

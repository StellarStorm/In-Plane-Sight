import threading
import time
from dataclasses import asdict

import httpx2
import pytest

from config import ApiKeysConfig
from ips.base import Aircraft, AircraftSource, SourceError, parse_aircraft
from ips.cache import CachedSource
from ips.fallback import Cooldown, FallbackSource
from ips.internet import (
    SERVICES,
    InternetServices,
    InternetSource,
    Service,
)
from ips.local import LocalSource
from tests.helpers import Clock

REAL_CLIENT = httpx2.Client
FI_URL = 'https://opendata.adsb.fi/api/v3/lat/1/lon/2/dist/3'
LOL_URL = 'https://api.adsb.lol/v2/lat/1/lon/2/dist/3'


def mock_client(handler) -> httpx2.Client:
    return REAL_CLIENT(transport=httpx2.MockTransport(handler))


def json_responder(payloads: dict[str, object], requested_urls: list[str]):
    """Answer each URL with its payload; a str payload is sent as raw text."""

    def respond(request: httpx2.Request) -> httpx2.Response:
        url = str(request.url)
        requested_urls.append(url)
        payload = payloads[url]
        if isinstance(payload, Exception):
            raise payload
        if isinstance(payload, int):
            return httpx2.Response(payload)
        if isinstance(payload, str):
            return httpx2.Response(200, text=payload)
        return httpx2.Response(200, json=payload)

    return respond


def client_factory(handler):
    def make_client(*args, **kwargs) -> httpx2.Client:
        return mock_client(handler)

    return make_client


@pytest.fixture
def upstream(monkeypatch):
    """Route ADS-B requests to canned answers per URL."""
    payloads: dict[str, object] = {}
    requested_urls: list[str] = []
    monkeypatch.setattr(
        'ips.internet.httpx2.Client',
        client_factory(json_responder(payloads, requested_urls)),
    )
    monkeypatch.setattr('ips.internet.REQUEST_GAP_SECONDS', 0)
    return payloads, requested_urls


def internet(*names: str, **api_keys: str) -> InternetServices:
    return InternetServices(
        list(names or ('adsb.fi', 'adsb.lol')), ApiKeysConfig(**api_keys)
    )


class SequenceSource(AircraftSource):
    def __init__(self, responses: list[list[Aircraft]]):
        self._responses = iter(responses)
        self.fetch_count = 0

    def fetch(self) -> list[Aircraft]:
        self.fetch_count += 1
        return next(self._responses)


def test_parse_aircraft_normalizes_adsb_fields():
    aircraft = parse_aircraft(
        {
            'hex': 'abc123',
            'flight': '  SWA42  ',
            'lat': 39.95,
            'lon': -75.16,
            'alt_baro': 12000.9,
            'gs': 210.6,
            'track': 179.5,
            't': 'B738',
            'category': 'A3',
            'baro_rate': -512.8,
        }
    )

    assert aircraft == Aircraft(
        icao='abc123',
        callsign='SWA42',
        lat=39.95,
        lon=-75.16,
        altitude_ft=12000,
        speed_kts=211,
        heading=179.5,
        aircraft_type='B738',
        vertical_rate_fpm=-512,
        category='A3',
        description='BOEING 737-800',
    )


@pytest.mark.parametrize(
    ('raw', 'expected'),
    [
        ({'t': 'C30J'}, 'LOCKHEED MARTIN C-130J Super Hercules'),
        (
            {'t': 'C30J', 'desc': 'Lockheed Martin HC-130J Hercules'},
            'LOCKHEED MARTIN C-130J Super Hercules',
        ),
        ({'t': 'B742'}, 'BOEING 747-200'),
        ({'t': 'B742', 'hex': 'adfeb3'}, 'BOEING E-4B Nightwatch'),
        ({'t': 'B742', 'hex': 'adfeb4'}, 'BOEING E-4B Nightwatch'),
        ({'t': 'B742', 'hex': 'adfeb5'}, 'BOEING E-4B Nightwatch'),
        ({'t': 'B742', 'hex': 'adfeb6'}, 'BOEING E-4B Nightwatch'),
        ({'t': 'B742', 'hex': 'adfdf8'}, 'BOEING VC-25A'),
        ({'t': 'B742', 'hex': 'ADFDF9'}, 'BOEING VC-25A'),
        ({'t': '????'}, None),
        ({}, None),
    ],
)
def test_description_comes_from_the_type_code(raw, expected):
    assert parse_aircraft(raw).description == expected


@pytest.mark.parametrize(
    ('rates', 'expected'),
    [
        ({'baro_rate': -512, 'geom_rate': 960}, -512),
        ({'baro_rate': 0, 'geom_rate': 960}, 0),
        ({'geom_rate': 960}, 960),
        ({'baro_rate': None, 'geom_rate': 960}, 960),
        ({}, None),
    ],
)
def test_geom_rate_is_only_a_fallback_for_baro_rate(rates, expected):
    assert parse_aircraft(rates).vertical_rate_fpm == expected


def test_parse_aircraft_handles_missing_and_ground_values():
    aircraft = parse_aircraft(
        {'flight': '   ', 'alt_baro': 'ground', 'gs': 'unknown'}
    )

    assert aircraft == Aircraft(
        icao='',
        on_ground=True,
    )

    assert asdict(aircraft)['origin'] is None
    assert asdict(aircraft)['destination'] is None


def test_internet_source_parses_aircraft_and_filters_missing_positions(
    upstream,
):
    valid_aircraft = {
        'hex': 'abc123',
        'flight': ' TEST1 ',
        'lat': 39.95,
        'lon': -75.16,
        'alt_baro': 12000,
        'gs': 210.6,
        'track': 90,
        't': 'A320',
        'baro_rate': 0,
    }
    payload = {
        'ac': [
            valid_aircraft,
            {'hex': 'def456', 'lat': 39.95, 'lon': None},
        ]
    }
    payloads, requested_urls = upstream
    payloads[LOL_URL] = payload

    aircraft = InternetSource(LOL_URL).fetch()

    assert requested_urls == [LOL_URL]
    assert aircraft == [
        Aircraft(
            icao='abc123',
            callsign='TEST1',
            lat=39.95,
            lon=-75.16,
            altitude_ft=12000,
            speed_kts=211,
            heading=90,
            aircraft_type='A320',
            vertical_rate_fpm=0,
            description='AIRBUS A-320',
        )
    ]


def test_local_source_parses_dump1090_aircraft_list(
    monkeypatch: pytest.MonkeyPatch,
):
    payload = {
        'aircraft': [
            {'hex': 'abc123', 'flight': 'LOCAL1', 'lat': 39.95, 'lon': -75.16},
            {'hex': 'def456', 'lat': None, 'lon': -75.16},
        ]
    }
    requested_urls: list[str] = []
    url = 'http://receiver.test/aircraft.json'
    monkeypatch.setattr(
        'ips.local.httpx2.Client',
        client_factory(json_responder({url: payload}, requested_urls)),
    )

    aircraft = LocalSource('http://receiver.test/aircraft.json').fetch()

    assert requested_urls == ['http://receiver.test/aircraft.json']
    assert [item.icao for item in aircraft] == ['abc123']


class FailingSource(AircraftSource):
    def __init__(self):
        self.fetch_count = 0

    def fetch(self) -> list[Aircraft]:
        self.fetch_count += 1
        raise SourceError('down')


def test_cached_source_refetches_when_ttl_expires(monkeypatch):
    first_result = [Aircraft('abc123')]
    second_result = [Aircraft('def456')]
    source = SequenceSource([first_result, second_result])
    cached = CachedSource(source, ttl_seconds=1)
    times = iter([10.0, 10.5, 11.0])

    def clock() -> float:
        return next(times)

    monkeypatch.setattr('ips.cache.time.monotonic', clock)

    assert cached.fetch() == first_result
    assert cached.fetch() == first_result
    assert cached.fetch() == second_result
    assert source.fetch_count == 2


class SlowSource(AircraftSource):
    def __init__(self):
        self.fetch_count = 0

    def fetch(self) -> list[Aircraft]:
        self.fetch_count += 1
        time.sleep(0.1)
        return [Aircraft('abc123')]


def test_cached_source_makes_one_upstream_call_for_concurrent_polls():
    source = SlowSource()
    cached = CachedSource(source, ttl_seconds=15)
    threads = [threading.Thread(target=cached.fetch) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert source.fetch_count == 1


@pytest.mark.parametrize(
    'body',
    ['<html>Just a moment...</html>', {'ac': None}, ['not', 'a', 'dict'], {}],
)
def test_unusable_response_is_a_source_error(upstream, body):
    payloads, _ = upstream
    payloads[LOL_URL] = body
    with pytest.raises(SourceError):
        InternetSource(LOL_URL).fetch()


def test_http_error_is_a_source_error(upstream):
    payloads, _ = upstream
    payloads[LOL_URL] = 503
    with pytest.raises(SourceError):
        InternetSource(LOL_URL).fetch()


def test_fallback_is_used_when_primary_sends_garbage(upstream):
    payloads, requested_urls = upstream
    payloads[FI_URL] = '<html>busy</html>'
    payloads[LOL_URL] = {'ac': [{'hex': 'abc123', 'lat': 1, 'lon': 2}]}

    aircraft = internet().area_source(1, 2, 3).fetch()

    assert [item.icao for item in aircraft] == ['abc123']
    assert requested_urls == [FI_URL, LOL_URL]


def test_fallback_raises_when_both_fail():
    source = FallbackSource(FailingSource(), FailingSource(), Cooldown())
    with pytest.raises(SourceError):
        source.fetch()


def test_failed_primary_is_left_alone_until_the_cooldown_ends():
    clock = Clock()
    primary = FailingSource()
    fallback = SequenceSource([[Aircraft('one')], [Aircraft('two')], []])
    source = FallbackSource(primary, fallback, Cooldown(5, clock))

    assert source.fetch() == [Aircraft('one')]
    clock.now += 5 * 60 - 1
    assert source.fetch() == [Aircraft('two')]
    assert primary.fetch_count == 1

    clock.now += 1
    source.fetch()
    assert primary.fetch_count == 2


def test_recovered_primary_is_used_again():
    clock = Clock()
    cooldown = Cooldown(5, clock)
    cooldown.start()
    primary = SequenceSource([[Aircraft('primary')]])
    fallback = SequenceSource([[Aircraft('fallback')]])
    source = FallbackSource(primary, fallback, cooldown)

    assert source.fetch() == [Aircraft('fallback')]
    clock.now += 5 * 60
    assert source.fetch() == [Aircraft('primary')]


def test_area_and_callsign_lookups_share_the_cooldown(upstream):
    payloads, requested_urls = upstream
    _, lol_callsign = callsign_urls('UAL1')
    payloads[FI_URL] = 429
    payloads[LOL_URL] = AIRBORNE
    payloads[lol_callsign] = AIRBORNE

    services = internet()
    services.area_source(1, 2, 3).fetch()
    services.lookup_callsign('UAL1')

    assert requested_urls == [FI_URL, LOL_URL, lol_callsign]


def callsign_urls(callsign: str) -> list[str]:
    return [
        SERVICES[name].callsign_url.format(callsign=callsign)
        for name in ('adsb.fi', 'adsb.lol')
    ]


AIRBORNE = {'ac': [{'hex': 'abc123', 'flight': 'UAL1', 'lat': 1, 'lon': 2}]}


def test_lookup_callsign_uses_adsb_lol_when_adsb_fi_fails(upstream):
    payloads, requested_urls = upstream
    fi, lol = callsign_urls('UAL1')
    payloads[fi] = '<html>busy</html>'
    payloads[lol] = AIRBORNE

    aircraft = internet().lookup_callsign('UAL1')
    assert [item.icao for item in aircraft] == ['abc123']
    assert requested_urls == [fi, lol]


def test_services_are_tried_in_the_configured_order(upstream, monkeypatch):
    payloads, requested_urls = upstream
    third = 'https://third.example/UAL1'
    monkeypatch.setitem(
        SERVICES, 'third', Service('', 'https://third.example/{callsign}')
    )
    fi, lol = callsign_urls('UAL1')
    payloads.update({fi: AIRBORNE, lol: 503, third: 503})

    services = internet('adsb.lol', 'third', 'adsb.fi')
    services.lookup_callsign('UAL1')
    assert requested_urls == [lol, third, fi]

    # The ones that failed are left alone for a while.
    services.lookup_callsign('UAL1')
    assert requested_urls == [lol, third, fi, fi]


def test_log_shows_the_service_order_and_only_the_end_of_a_key(
    upstream, caplog
):
    payloads, _ = upstream
    fi, lol = callsign_urls('UAL1')
    payloads.update({fi: 503, lol: AIRBORNE})

    with caplog.at_level('DEBUG', logger='ips.internet'):
        internet(adsb_lol='sk-secret-1234').lookup_callsign('UAL1')

    assert 'primary adsb.fi, fallback adsb.lol' in caplog.text
    assert 'opendata.adsb.fi with no API key' in caplog.text
    assert 'api.adsb.lol with API key ending in 1234' in caplog.text
    assert 'sk-secret' not in caplog.text


def test_requests_to_a_service_are_a_second_apart(upstream, monkeypatch):
    clock = Clock()
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        clock.now += seconds

    monkeypatch.setattr('ips.internet.REQUEST_GAP_SECONDS', 1)
    monkeypatch.setattr('ips.internet.time.monotonic', clock)
    monkeypatch.setattr('ips.internet.time.sleep', sleep)
    payloads, _ = upstream
    fi, lol = callsign_urls('UAL1')
    payloads.update({FI_URL: AIRBORNE, fi: 503, lol: AIRBORNE})
    services = internet()

    services.area_source(1, 2, 3).fetch()
    clock.now += 0.25
    # adsb.fi was just used, but adsb.lol was not.
    services.lookup_callsign('UAL1')
    assert waits == [0, 0.75, 0]


def test_a_single_service_has_no_fallback(upstream):
    payloads, requested_urls = upstream
    _, lol = callsign_urls('UAL1')
    payloads[lol] = 503
    with pytest.raises(SourceError):
        internet('adsb.lol').lookup_callsign('UAL1')
    assert requested_urls == [lol]


def test_api_key_is_sent_to_adsb_lol_only(monkeypatch):
    sent_keys = {}

    def respond(request: httpx2.Request) -> httpx2.Response:
        sent_keys[request.url.host] = request.headers.get('x-api-key')
        return httpx2.Response(503)

    def make_client(*args, headers, **kwargs) -> httpx2.Client:
        return REAL_CLIENT(
            transport=httpx2.MockTransport(respond), headers=headers
        )

    monkeypatch.setattr('ips.internet.httpx2.Client', make_client)
    with pytest.raises(SourceError) as error:
        internet(adsb_lol='secret').area_source(1, 2, 3).fetch()
    assert sent_keys == {'opendata.adsb.fi': None, 'api.adsb.lol': 'secret'}
    assert 'secret' not in str(error.value)


def test_lookup_callsign_fails_when_both_fail(upstream):
    payloads, _ = upstream
    fi, lol = callsign_urls('UAL1')
    payloads[fi] = 503
    payloads[lol] = '<html>busy</html>'
    with pytest.raises(SourceError):
        internet().lookup_callsign('UAL1')


def test_parse_aircraft_tolerates_null_callsign():
    assert parse_aircraft({'flight': None}).callsign is None

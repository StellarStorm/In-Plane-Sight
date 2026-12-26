import pytest

from ips.base import parse_aircraft
from ips.military import military_branch

US_MILITARY = 'ae1178'
US_CIVIL = 'a12345'
CANADIAN = 'c2b3ff'


@pytest.mark.parametrize(
    ('callsign', 'expected'),
    [
        ('C6564', 'US Coast Guard'),
        ('R08881', 'US Army'),
        ('G21302', 'US National Guard'),
        ('A12345', 'US Air Force'),
        ('VVGA21', 'US Navy'),
        ('VM4C236', 'US Marine Corps'),
    ],
)
def test_service_prefix_names_the_branch(callsign, expected):
    assert military_branch(US_MILITARY, callsign) == expected


@pytest.mark.parametrize(
    ('callsign', 'expected'),
    [
        ('RCH244', 'US Air Force'),
        ('SAM080', 'US Air Force'),
        ('PAT07', 'US Army'),
        ('CNV4521', 'US Navy'),
    ],
)
def test_us_military_designator_names_the_branch(callsign, expected):
    assert military_branch(US_MILITARY, callsign) == expected


def test_foreign_military_designator_names_the_service():
    assert military_branch(CANADIAN, 'CFC4039') == 'Canadian Armed Forces'
    assert military_branch('43c6f2', 'RRR9952') == 'Royal Air Force'


@pytest.mark.parametrize('callsign', ['BEEF42', 'JOLLY12', 'SAMP316', None])
def test_us_military_address_without_a_service_callsign(callsign):
    assert military_branch(US_MILITARY, callsign) == 'US Military'


@pytest.mark.parametrize('icao', ['adfeb3', 'ADFDF8'])
def test_air_force_747_needs_no_service_callsign(icao):
    assert military_branch(icao, None) == 'US Air Force'


@pytest.mark.parametrize(
    ('icao', 'callsign'),
    [
        # A service prefix only counts on a US military address.
        (US_CIVIL, 'C6564'),
        (US_CIVIL, 'N12345'),
        (US_CIVIL, 'AAL2222'),
        (CANADIAN, 'BEEF42'),
        ('', None),
        ('not-hex', 'JOLLY12'),
    ],
)
def test_civil_aircraft_have_no_branch(icao, callsign):
    assert military_branch(icao, callsign) is None


def test_civil_address_with_military_designator_is_still_military():
    """Some military aircraft carry civil registrations."""
    assert military_branch(US_CIVIL, 'PAT987') == 'US Army'


def test_last_us_civil_address_is_not_military():
    assert military_branch('adf7c7', 'C6564') is None
    assert military_branch('adf7c8', 'C6564') == 'US Coast Guard'


def test_parse_aircraft_sets_the_branch():
    aircraft = parse_aircraft({'hex': 'AE2660', 'flight': 'C6506   '})
    assert aircraft.military_branch == 'US Coast Guard'

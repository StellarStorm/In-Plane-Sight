from ips.airport_codes import (
    airport_display_code,
    airport_position,
    airports_near,
)


def test_airports_are_found_by_icao_code_or_faa_location_id():
    assert airport_position('KPHL') == airport_position(' phl ')
    assert airport_display_code('PHL') == 'PHL'
    # Blairstown has no ICAO or IATA code, only the FAA id 1N7.
    lat, lon = airport_position('1N7')
    assert (round(lat), round(lon)) == (41, -75)
    assert airport_display_code('1N7') == '1N7'
    assert airport_position('ZZZZ') is None
    assert airport_position(None) is None


def test_airport_display_code_maps_iata_and_falls_back_to_icao():
    assert airport_display_code('KPHL') == 'PHL'
    assert airport_display_code('EGLL') == 'LHR'
    assert airport_display_code('ZZZZ') == 'ZZZZ'
    assert airport_display_code(None) is None


def test_airports_near_a_point():
    lat, lon = airport_position('KPHL')
    near = {airport['icao'] for airport in airports_near(lat, lon, 20)}
    assert {'KPHL', 'KPNE'} <= near
    assert 'KJFK' not in near

"""The military service flying an aircraft, read from what it broadcasts.

The FAA leaves almost all military flights out of its public SWIM feeds, so
there is nothing to look up while they fly. Instead this reads two things
the aircraft sends:

- Its Mode S address. The US gives civil aircraft addresses computed from
  their N-numbers, which fill A00001-ADF7C7. The rest of the US block is
  military.
- Its callsign. Military flights often file a service prefix and serial
  number (FAA JO 7110.65, TBL 2-3-6), or an ICAO designator assigned to a
  military operator (FAA JO 7340.2, Chapter 3). Tactical callsigns such as
  BEEF42 do not name a service.
"""

import json
import re
from pathlib import Path

from ips.callsigns import normalize_callsign

STATIC_DIR = Path(__file__).resolve().parent.parent / 'static'
US_MILITARY_ADDRESSES = range(0xADF7C8, 0xB00000)

# Type code B742 covers the VC-25A and E-4B as well as the 747-200, so only
# the address tells them apart.
US_AIR_FORCE_747S = {
    'adfdf8': 'BOEING VC-25A',
    'adfdf9': 'BOEING VC-25A',
    'adfeb3': 'BOEING E-4B Nightwatch',
    'adfeb4': 'BOEING E-4B Nightwatch',
    'adfeb5': 'BOEING E-4B Nightwatch',
    'adfeb6': 'BOEING E-4B Nightwatch',
}

# Branch of service prefixes, FAA JO 7110.65 TBL 2-3-6. Navy and Marine
# Corps fleet aircraft follow the prefix with letters as well as digits.
US_SERVICE_PREFIXES = [
    (re.compile(r'VV[A-Z0-9]*\d'), 'US Navy'),
    (re.compile(r'VM[A-Z0-9]*\d'), 'US Marine Corps'),
    (re.compile(r'A\d+'), 'US Air Force'),
    (re.compile(r'C\d+'), 'US Coast Guard'),
    (re.compile(r'G\d+'), 'US National Guard'),
    (re.compile(r'R\d+'), 'US Army'),
]

# ICAO designators of military operators, from FAA JO 7340.2 Chapter 3.
with open(STATIC_DIR / 'military_designators.json') as f:
    military_designators = json.load(f)

DESIGNATOR_CALLSIGN = re.compile(r'([A-Z]{3})\d')


def military_branch(icao: str, callsign: str | None) -> str | None:
    """The service flying an aircraft, such as "US Air Force", "US
    Military" when it is US military but nothing says which service, or
    None when nothing marks it as military."""
    callsign = normalize_callsign(callsign)
    designator = DESIGNATOR_CALLSIGN.match(callsign)
    if designator and designator.group(1) in military_designators:
        return military_designators[designator.group(1)]
    try:
        address = int(icao, 16)
    except ValueError:
        return None
    if address not in US_MILITARY_ADDRESSES:
        return None
    if icao.lower() in US_AIR_FORCE_747S:
        return 'US Air Force'
    for pattern, branch in US_SERVICE_PREFIXES:
        if pattern.fullmatch(callsign):
            return branch
    return 'US Military'

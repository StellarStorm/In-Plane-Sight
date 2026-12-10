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

import re

US_MILITARY_ADDRESSES = range(0xADF7C8, 0xB00000)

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
MILITARY_DESIGNATORS = {
    # United States
    'AIO': 'US Air Force',
    'DOD': 'US Air Force',
    'QID': 'US Air Force',
    'RCH': 'US Air Force',
    'SAM': 'US Air Force',
    'GKA': 'US Army',
    'PAT': 'US Army',
    'USR': 'US Army',
    'CNV': 'US Navy',
    'BTB': 'US Air National Guard',
    'CGD': 'US Air National Guard',
    'GDQ': 'US Air National Guard',
    'PNG': 'US Air National Guard',
    'TNG': 'US Air National Guard',
    'WAG': 'US Air National Guard',
    # Elsewhere
    'AAC': 'British Army',
    'AFB': 'Bulgarian Air Force',
    'AFP': 'Portuguese Air Force',
    'AME': 'Spanish Armed Forces',
    'ASF': 'Austrian Air Force',
    'ASY': 'Royal Australian Air Force',
    'BAF': 'Belgian Air Force',
    'BEM': 'Venezuelan Air Force',
    'BRS': 'Brazilian Air Force',
    'CEF': 'Czech Air Force',
    'CFC': 'Canadian Armed Forces',
    'CKJ': 'PLA Air Force',
    'CTM': 'French Air Force',
    'DAF': 'Danish Air Force',
    'DAR': 'Danish Army',
    'DNY': 'Danish Navy',
    'EEF': 'Estonian Air Force',
    'EGY': 'Egyptian Air Force',
    'EVY': 'Royal Australian Air Force',
    'EXB': 'Brazilian Army',
    'FAC': 'Colombian Air Force',
    'FAE': 'Ecuadorian Air Force',
    'FAF': 'French Air Force',
    'FAG': 'Argentine Air Force',
    'FAM': 'Mexican Air Force',
    'FNF': 'Finnish Air Force',
    'FPR': 'Peruvian Air Force',
    'GAF': 'German Air Force',
    'GAM': 'German Army',
    'GHF': 'Ghana Air Force',
    'GNY': 'German Navy',
    'HAF': 'Hellenic Air Force',
    'HLA': 'Hellenic Army',
    'HNA': 'Hellenic Navy',
    'HRZ': 'Croatian Air Force',
    'HUF': 'Hungarian Air Force',
    'HVK': 'Turkish Air Force',
    'IAF': 'Israeli Air Force',
    'IAM': 'Italian Air Force',
    'IFC': 'Indian Air Force',
    'INP': 'Peruvian Navy',
    'IRL': 'Irish Air Corps',
    'KIW': 'Royal New Zealand Air Force',
    'KRC': 'New Zealand Defence Force',
    'LAF': 'Latvian Air Force',
    'LBF': 'Libyan Air Force',
    'LMG': 'South African Air Force',
    'LYF': 'Lithuanian Air Force',
    'MBR': 'Brazilian Navy',
    'MJN': 'Royal Air Force of Oman',
    'NAF': 'Royal Netherlands Air Force',
    'NDF': 'Namibian Defence Force',
    'NGR': 'Nigerian Air Force',
    'NOW': 'Royal Norwegian Air Force',
    'NRN': 'Royal Netherlands Navy',
    'NVY': 'Royal Navy',
    'NYB': 'Belgian Navy',
    'PCT': 'German Navy',
    'PLF': 'Polish Air Force',
    'PNY': 'Polish Navy',
    'POA': 'Portuguese Army',
    'PON': 'Portuguese Navy',
    'RFF': 'Russian Air Force',
    'RFR': 'Royal Air Force',
    'RJZ': 'Royal Jordanian Air Force',
    'RMF': 'Royal Malaysian Air Force',
    'ROF': 'Romanian Air Force',
    'RRR': 'Royal Air Force',
    'RSF': 'Royal Saudi Air Force',
    'SAF': 'Republic of Singapore Air Force',
    'SQF': 'Slovak Air Force',
    'SRB': 'Serbian Air Force',
    'SUI': 'Swiss Air Force',
    'SVF': 'Swedish Armed Forces',
    'TUN': 'Tunisian Air Force',
    'UAF': 'UAE Air Force',
}

DESIGNATOR_CALLSIGN = re.compile(r'([A-Z]{3})\d')


def military_branch(icao: str, callsign: str | None) -> str | None:
    """The service flying an aircraft, such as "US Air Force", "US
    Military" when it is US military but the callsign does not say which
    service, or None when nothing marks it as military."""
    callsign = ''.join((callsign or '').split()).upper()
    designator = DESIGNATOR_CALLSIGN.match(callsign)
    if designator and designator.group(1) in MILITARY_DESIGNATORS:
        return MILITARY_DESIGNATORS[designator.group(1)]
    try:
        address = int(icao, 16)
    except ValueError:
        return None
    if address not in US_MILITARY_ADDRESSES:
        return None
    for pattern, branch in US_SERVICE_PREFIXES:
        if pattern.fullmatch(callsign):
            return branch
    return 'US Military'

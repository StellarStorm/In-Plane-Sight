def normalize_callsign(callsign: str | None) -> str:
    """The form callsigns are compared and stored in: no spaces, upper case.
    Empty when there is no callsign."""
    return ''.join((callsign or '').split()).upper()

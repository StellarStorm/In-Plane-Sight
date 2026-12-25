from ips.base import Aircraft, AircraftSource


class Clock:
    """A clock that moves only when a test sets `now`."""

    def __init__(self, now: float = 1000.0):
        self.now = now

    def __call__(self) -> float:
        return self.now


class FixedSource(AircraftSource):
    """Always returns the same aircraft."""

    def __init__(self, aircraft: list[Aircraft]):
        self._aircraft = aircraft

    def fetch(self) -> list[Aircraft]:
        return self._aircraft

import time
from collections.abc import Callable

from ips.base import Aircraft, AircraftSource, SourceError
from ips.logging_config import get_logger

logger = get_logger(__name__)


class Cooldown:
    """A break from a service after it fails, as retrying a service that is
    limiting requests can prolong the limit.

    Limits usually cover everything sent to a service, so sources that use
    the same one should share a Cooldown.
    """

    def __init__(
        self,
        minutes: float = 5,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.minutes = minutes
        self._clock = clock
        self._ends_at: float | None = None

    def start(self) -> None:
        self._ends_at = self._clock() + self.minutes * 60

    def active(self) -> bool:
        return self._ends_at is not None and self._clock() < self._ends_at


class FallbackSource(AircraftSource):
    """Uses a secondary source while the primary source is failing."""

    def __init__(
        self,
        primary: AircraftSource,
        fallback: AircraftSource,
        cooldown: Cooldown,
    ):
        self._primary = primary
        self._fallback = fallback
        self._cooldown = cooldown

    def fetch(self) -> list[Aircraft]:
        if not self._cooldown.active():
            try:
                return self._primary.fetch()
            except SourceError as error:
                self._cooldown.start()
                logger.warning(
                    'Using the fallback source for '
                    f'{self._cooldown.minutes:g} minutes. {error}'
                )
        return self._fallback.fetch()

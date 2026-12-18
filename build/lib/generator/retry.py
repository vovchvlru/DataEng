"""Bounded exponential backoff; the stop signal interrupts retry waiting."""
from __future__ import annotations

import logging
import random
from threading import Event
from typing import Callable, TypeVar

from .config import Settings

T = TypeVar("T")
log = logging.getLogger(__name__)


class RetryError(RuntimeError):
    pass


class RetryPolicy:
    def __init__(self, settings: Settings, stop: Event,
                 wait: Callable[[float], bool] | None = None) -> None:
        self.settings = settings
        self.stop = stop
        self.wait = wait or stop.wait
        self.rng = random.Random()

    def execute(self, operation: Callable[[], T], label: str) -> T:
        for attempt in range(1, self.settings.retry_attempts + 1):
            try:
                return operation()
            except ValueError:
                # Invalid settings or incompatible stored dataset cannot be
                # repaired by retrying a network request.
                raise
            except Exception as exc:
                if attempt == self.settings.retry_attempts or self.stop.is_set():
                    raise RetryError(f"{label} failed after {attempt} attempt(s)") from exc
                base = min(self.settings.retry_max_delay,
                           self.settings.retry_base_delay * 2 ** (attempt - 1))
                delay = min(self.settings.retry_max_delay, base * self.rng.uniform(.85, 1.15))
                log.warning("%s: attempt %d failed (%s); retry in %.2fs",
                            label, attempt, type(exc).__name__, delay)
                if self.wait(delay):
                    raise RetryError(f"{label}: interrupted during retry") from exc
        raise AssertionError("Unreachable")

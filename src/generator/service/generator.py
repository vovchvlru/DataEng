from __future__ import annotations

from dataclasses import asdict
from datetime import UTC, datetime
import json
from threading import Event

from ..config import Settings
from ..generation.orders import OrderGenerator


class GeneratorService:
    def __init__(
        self,
        settings: Settings,
        generator: OrderGenerator,
        stop: Event,
    ) -> None:
        self.settings = settings
        self.generator = generator
        self.stop = stop

    def run(self, once: bool = False) -> None:
        while not self.stop.is_set():
            events = self.generator.generate_batch(datetime.now(UTC))
            print(
                json.dumps(
                    [asdict(event) for event in events],
                    default=str,
                    ensure_ascii=False,
                ),
                flush=True,
            )
            if once:
                return
            self.stop.wait(self.settings.interval_seconds)

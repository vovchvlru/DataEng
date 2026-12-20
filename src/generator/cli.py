from __future__ import annotations

import argparse
import signal
from threading import Event

from .config import Settings
from .generation.catalog import Catalog
from .generation.orders import OrderGenerator
from .service import GeneratorService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate synthetic auto-parts order batches")
    parser.add_argument("--once", action="store_true", help="generate one batch and exit")
    args = parser.parse_args(argv)

    settings = Settings.from_env()
    generator = OrderGenerator(settings, Catalog(settings))
    stop = Event()

    def handle_signal(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    GeneratorService(settings, generator, stop).run(once=args.once)
    return 0

"""Command-line entry point for demo and continuous service."""
from __future__ import annotations

import argparse
from collections import Counter
import logging
import signal
import sys
from threading import Event

from .config import Settings
from .repository import ClickHouseRepository, MemoryRepository
from .retry import RetryError
from .service import GeneratorService


def print_demo(repository: MemoryRepository) -> None:
    items = list(repository.items.values())
    catalog = repository.catalog
    print("\n" + "=" * 84)
    print("AUTOPARTS | GENERATOR DEMO")
    print("=" * 84)
    print(f"Orders: {len({item.order_id for item in items}):,} | "
          f"Order items: {len(items):,} | Inserts: {len(repository.batches):,}")
    if not items or catalog is None:
        return
    print(f"Users: {len(catalog.users):,}  Products: {len(catalog.products):,}  "
          f"Cities: {len(catalog.cities)}  Dates: {len(repository.dates)}")
    print(f"Period: {items[0].timestamp.isoformat()} - {items[-1].timestamp.isoformat()}")
    print(f"Total sales (before returns): {sum(item.total_amount for item in items):,.2f} RUB")
    print(f"Returns (units): {sum(item.returned_quantity for item in items)}")
    print(f"Anomalies (items): {sum(item.is_anomaly for item in items)}")
    print("Categories:", dict(Counter(catalog.products[item.product_id - 1].category for item in items)))
    print("Anomaly types:", dict(Counter(item.anomaly_type for item in items if item.is_anomaly)))
    print("\nSample fact records:")
    print(f"{'ORDER ID':>14} {'SKU':>5} {'QTY':>4} {'PRICE':>10} {'DISC%':>6} "
          f"{'AMOUNT':>11} {'RET':>4} {'ANOMALY':<14}")
    for item in items[:8]:
        print(f"{item.order_id:>14} {item.product_id:>5} {item.quantity:>4} "
              f"{item.price:>10.2f} {item.discount:>6} {item.total_amount:>11.2f} "
              f"{item.returned_quantity:>4} {item.anomaly_type:<14}")
    print("=" * 84)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Auto-parts shop order generator")
    parser.add_argument("--repository", choices=("memory", "clickhouse"), default="memory")
    parser.add_argument("--once", action="store_true", help="generate one batch and exit")
    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        stream=sys.stdout,
    )
    log = logging.getLogger("generator")
    stop = Event()

    def handle_signal(signum: int, _frame: object) -> None:
        # Signal handler only requests a stop; normal code drains the buffer.
        stop.set()

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)
    try:
        settings = Settings.from_env()
        repository = (MemoryRepository() if args.repository == "memory"
                      else ClickHouseRepository(settings))
        # In-memory operation is always finite by default; real continuous run
        # needs persistent storage to avoid filling RAM.
        once = args.once or args.repository == "memory"
        service = GeneratorService(settings, repository, stop)
        service.run(once)
        if isinstance(repository, MemoryRepository):
            print_demo(repository)
        return 0
    except RetryError as exc:
        if stop.is_set():
            log.warning("Stopped during DB outage; pending events can be regenerated on restart: %s", exc)
            return 130
        log.error("%s; cause: %s", exc, exc.__cause__)
        return 1
    except (ValueError, OSError) as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

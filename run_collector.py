"""Command-line entry point: seed demo data and/or collect on a schedule."""

import argparse
import logging

from infra_monitor import seed_demo_history
from setup_system import build_collector


def main() -> None:
    parser = argparse.ArgumentParser(description="Infrastructure monitor collector")
    parser.add_argument("--seed", action="store_true", help="clear the DB and load 7 days of simulated history")
    parser.add_argument("--interval", type=float, default=60, help="seconds between cycles")
    parser.add_argument("--cycles", type=int, default=None, help="stop after N cycles (default: run forever)")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    collector = build_collector()
    if args.seed:
        collector.storage.clear()
        print(f"seeded {seed_demo_history(collector.storage)} readings")
    collector.run_forever(args.interval, args.cycles)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
from __future__ import annotations

import argparse
import time

from dispatcher.kernel import DispatcherKernel


def main() -> None:
    parser = argparse.ArgumentParser(description="Vesper OS Dispatcher Kernel loop")
    parser.add_argument("--once", action="store_true", help="run one dispatcher tick and exit")
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between ticks")
    args = parser.parse_args()

    kernel = DispatcherKernel()
    kernel.ensure_dirs()

    while True:
        handled = kernel.tick()
        print(f"dispatcher_tick handled={handled}")
        if args.once:
            return
        time.sleep(args.interval)


if __name__ == "__main__":
    main()

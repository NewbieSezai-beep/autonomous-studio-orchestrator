#!/usr/bin/env python3
from __future__ import annotations

from dispatcher.config import KernelConfig
from dispatcher.kernel import DispatcherKernel


def main() -> None:
    config = KernelConfig()
    kernel = DispatcherKernel(config)
    kernel.ensure_dirs()
    print(f"Vesper OS filesystem ready: {config.base_dir}")
    print(f"Queue: {config.queue_dir}")
    print(f"Audit logs: {config.audit_dir}")


if __name__ == "__main__":
    main()

"""Integrated Raspberry Pi entry point."""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
from pathlib import Path

from http_server import TOKEN
from pi_service import PiService
from shutdown import DEFAULT_LOG, ShutdownReport


def main(stop: threading.Event, *, bench: bool = False,
         report: ShutdownReport | None = None, shutdown_log: Path = DEFAULT_LOG) -> None:
    if not TOKEN:
        raise SystemExit("Hãy đặt biến môi trường PI_API_TOKEN")
    service = PiService(stop, report if report is not None else ShutdownReport(),
                        token=TOKEN, bench=bench, shutdown_log=shutdown_log)
    try:
        service.start()
        service.wait()
    finally:
        service.stop()


if __name__ == "__main__":
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    stop = threading.Event()
    report = ShutdownReport()

    def request_stop(signum, *_):
        report.shutdown_reason = signal.Signals(signum).name
        stop.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)
    if sys.argv[1:] not in ([], ["--bench-console"]):
        raise SystemExit("Usage: python3 main.py [--bench-console]")
    main(stop, bench="--bench-console" in sys.argv, report=report)

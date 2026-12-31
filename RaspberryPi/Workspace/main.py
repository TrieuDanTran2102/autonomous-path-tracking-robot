"""Integrated Raspberry Pi entry point."""

from __future__ import annotations

import logging
import os
import signal
import sys
import threading
from pathlib import Path

from robot_pi.app.main_config import CONFIG_PATH, load_main_environment

try:
    load_main_environment()
except ValueError as exc:
    raise SystemExit(f"Pi configuration error: {exc}") from exc

from robot_pi.api.http_server import TOKEN
from robot_pi.app.pi_service import PiService
from robot_pi.app.shutdown import DEFAULT_LOG, ShutdownReport
from robot_pi.follower.follower_config import load_follower_config
from robot_pi.pose.pose_config import load_pose_thresholds


def main(stop: threading.Event, *, bench: bool = False,
         report: ShutdownReport | None = None, shutdown_log: Path = DEFAULT_LOG) -> None:
    if not TOKEN:
        raise SystemExit(f"Set PI_API_TOKEN in {CONFIG_PATH} or the environment")
    try:
        pose_thresholds = load_pose_thresholds()
        follower_config = load_follower_config()
    except ValueError as exc:
        raise SystemExit(f"Pi configuration error: {exc}") from exc
    service = PiService(stop, report if report is not None else ShutdownReport(),
                        token=TOKEN, bench=bench, shutdown_log=shutdown_log,
                        pose_thresholds=pose_thresholds, follower_config=follower_config)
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

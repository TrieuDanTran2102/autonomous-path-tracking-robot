#!/usr/bin/env python3
"""Drive the robot from the Raspberry Pi: forward, reverse, rotate-left, rotate-right, stop.

If the Pi service is running it owns the UART, so the run goes through the service.
Otherwise this script opens /dev/serial0 itself. Every run writes one CSV.
"""

from __future__ import annotations

import argparse
import http.client
import json
import logging
import os
from pathlib import Path
from secrets import randbelow
import signal
import threading
import time

from robot_pi.app.main_config import load_main_environment
from robot_pi.app.paths import DRIVE_LOG_DIR
from robot_pi.drive.drive_config import ACTIONS, DriveConfig
from robot_pi.drive.runner import (
    AFTER_STOP_LOG_S, DEFAULT_DURATION_S, STOP_ACTION, DriveManager, check_duration,
)
from robot_pi.uart.uart_frame import WHEELS
from robot_pi.uart.uart_protocol import UartProtocol

SERVICE = ("127.0.0.1", 8000)
UART_PORT = "/dev/serial0"
POLL_S = 0.05
FINISH_MARGIN_S = 8.0   # heartbeat wait, ACK timeouts and the samples after STOP
STOP_MARGIN_S = 3.0 + AFTER_STOP_LOG_S


class ServiceError(RuntimeError):
    """The service answered, but refused or could not do the request."""


class ReplacedRun(RuntimeError):
    pass


class ServiceDrive:
    """Same start/stop/status calls as DriveManager, through the local service."""

    def __init__(self, address=SERVICE, token: str = "") -> None:
        self.address = address
        self.token = token

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        connection = http.client.HTTPConnection(*self.address, timeout=2)
        try:
            connection.request(method, path,
                               body=None if payload is None else json.dumps(payload).encode(),
                               headers={"Authorization": f"Bearer {self.token}"})
            response = connection.getresponse()
            body = json.loads(response.read() or b"{}")
        except (http.client.HTTPException, ValueError) as exc:
            raise ConnectionError(f"no valid reply from the Pi service on port "
                                  f"{self.address[1]}: {exc}") from exc
        finally:
            connection.close()
        if response.status >= 400:
            hint = {401: " (set PI_API_TOKEN as in main.env)",
                    404: " (restart main.py with the new code)"}.get(response.status, "")
            raise ServiceError(f"service: {body.get('error', response.status)}{hint}")
        return body

    def running(self) -> bool:
        try:
            self._request("GET", "/v1/ping")
        except ConnectionRefusedError:
            return False
        return True

    def start(self, action: str, duration: float) -> str:
        return self._request("POST", "/v1/drive",
                             {"action": action, "duration_s": duration})["run_id"]

    def stop(self) -> str:
        return self._request("POST", "/v1/drive", {"action": STOP_ACTION})["run_id"]

    def status(self) -> dict:
        return self._request("GET", "/v1/drive")


def emergency_stop(drive) -> None:
    try:
        drive.stop()
    except (OSError, RuntimeError) as exc:
        print(f"STOP could not be sent: {exc}. Cut motor power.", flush=True)


def follow(drive, action: str, duration: float, interrupted: threading.Event) -> dict:
    """Start a run and wait for its result; an interruption or lost contact sends STOP."""
    try:
        run_id = drive.stop() if action == STOP_ACTION else drive.start(action, duration)
    except OSError:   # no answer: the run may have started
        emergency_stop(drive)
        raise
    deadline = time.monotonic() + FINISH_MARGIN_S + (0 if action == STOP_ACTION else duration)
    stop_sent = False
    try:
        while True:
            status = drive.status()
            if status["run_id"] != run_id:   # another client's run: leave it alone
                raise ReplacedRun("another run replaced this one")
            if status["state"] == "finished":
                return status["result"]
            if interrupted.is_set() and not stop_sent:
                print("Interrupted: sending STOP", flush=True)
                drive.stop()
                stop_sent = True
                deadline = time.monotonic() + STOP_MARGIN_S
            if time.monotonic() >= deadline:
                raise RuntimeError("no result from the run in time")
            time.sleep(POLL_S)
    except ReplacedRun:
        raise
    except (OSError, RuntimeError):
        emergency_stop(drive)
        raise


def report(result: dict) -> int:
    print(f"Result: {result['outcome']}" + (f" - {result['error']}" if result.get("error") else ""))
    if any((result.get("target_pwm") or {}).values()):
        print(f"Target PWM  (%): {result['target_pwm']}")
        print(f"Applied PWM (%): {result['applied_pwm'] or 'not reported'}"
              f" [{result['pwm_check']}]")
    if result.get("csv_error"):
        print(f"CSV incomplete: {result['csv_error']}")
    print(f"CSV: {result['csv']}")
    return 0 if result["outcome"] == "complete" else 1


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--simulate", action="store_true",
                        help="use an in-memory STM32; no UART, no motion")
    parser.add_argument("--log-dir", type=Path,
                        help=f"CSV folder when this script owns the UART (default {DRIVE_LOG_DIR})")
    parser.add_argument("--verbose", action="store_true", help="show UART log lines")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ACTIONS:
        sub = actions.add_parser(name)
        sub.add_argument("--duration", type=float, default=DEFAULT_DURATION_S, metavar="SECONDS")
    actions.add_parser(STOP_ACTION)
    actions.add_parser("show-pwm", help="print the saved PWM")
    save = actions.add_parser("set-pwm", help="save PWM for the next runs")
    save.add_argument("movement", choices=ACTIONS)
    save.add_argument("--all", type=int, metavar="PERCENT")
    for wheel in WHEELS:
        save.add_argument(f"--{wheel.lower()}", type=int, metavar="PERCENT")
    args = parser.parse_args(argv)
    if args.action in ACTIONS:
        try:
            check_duration(args.duration)
        except ValueError as exc:
            parser.error(str(exc))
    if args.action == "set-pwm":
        args.duty = {} if args.all is None else dict.fromkeys(WHEELS, args.all)
        args.duty.update({wheel: value for wheel in WHEELS
                          if (value := getattr(args, wheel.lower())) is not None})
        if not args.duty:
            parser.error("set-pwm needs --all, --fl, --fr, --rl or --rr")
    return args


def run_action(args, interrupted: threading.Event) -> dict:
    duration = getattr(args, "duration", 0.0)
    if not args.simulate:
        load_main_environment()
        service = ServiceDrive(token=os.environ.get("PI_API_TOKEN", ""))
        if service.running():
            print("UART: through the running Pi service")
            return follow(service, args.action, duration, interrupted)
    if args.simulate:
        from robot_pi.drive.sim_serial import SimulatedStm32Serial
        print("UART: simulated STM32, nothing moves")
        uart = UartProtocol("sim", serial_factory=SimulatedStm32Serial)
        log_dir = args.log_dir or DRIVE_LOG_DIR / "simulated"
    else:
        print(f"UART: {UART_PORT}")
        uart = UartProtocol(UART_PORT, initial_sequence=randbelow(255) + 1)
        log_dir = args.log_dir or DRIVE_LOG_DIR
    with uart:
        manager = DriveManager(uart, log_dir=log_dir, keep_alive=uart.alive)
        try:
            return follow(manager, args.action, duration, interrupted)
        finally:
            manager.close()


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.INFO if args.verbose else logging.WARNING,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = DriveConfig()
    interrupted = threading.Event()
    # SIGHUP covers a dropped SSH session.
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda *_: interrupted.set())
    try:
        if args.action == "set-pwm":
            config.update(args.movement, args.duty)
        if args.action in ("set-pwm", "show-pwm"):
            for movement, duty in config.load().items():
                print(f"{movement:13}" + "  ".join(f"{w}={duty[w]:3d}%" for w in WHEELS))
            print(f"Config: {config.path}")
            return 0
        if args.action != STOP_ACTION:
            config.ensure_saved()
        return report(run_action(args, interrupted))
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"Error: {exc}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

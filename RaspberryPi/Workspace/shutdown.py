"""Bounded UART shutdown and one structured summary per Pi process exit."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
import logging
from pathlib import Path
import time


log = logging.getLogger(__name__)
DEFAULT_LOG = Path(__file__).resolve().parent / "logs" / "pi_uart_shutdown.log"
STOP_WAIT_STEP = 0.02


@dataclass
class ShutdownReport:
    shutdown_reason: str = "requested"
    stop_result: str = "not_sent"
    failure_stage: str | None = None
    error: str | None = None
    failures: list[dict[str, str]] = field(default_factory=list)
    last_ack: str | None = None
    elapsed_ms: int = 0
    uart_closed: bool = False
    stop_command_id: str | None = None
    stop_seq: int | None = None
    _started_at: float | None = field(default=None, init=False, repr=False)

    def record_failure(self, stage: str, error: str) -> None:
        item = {"stage": stage, "error": error}
        if item not in self.failures:
            self.failures.append(item)
        if self.failure_stage is None:
            self.failure_stage = stage
            self.error = error

    def log_line(self) -> str:
        values = asdict(self)
        values.pop("_started_at")
        return json.dumps({"time_utc": datetime.now(timezone.utc).isoformat(),
                           **values}, ensure_ascii=False)


def open_shutdown_log(path: Path = DEFAULT_LOG):
    path.parent.mkdir(parents=True, exist_ok=True)
    return path.open("a", encoding="utf-8", buffering=1)


def shutdown_uart(uart, report: ShutdownReport, http_thread) -> None:
    """Request one priority STOP and respect an already pending STOP deadline."""
    report._started_at = time.monotonic()
    if uart is None:
        report.stop_result = "uart_unavailable"
        return
    uart.inhibit_motion()
    try:
        command_id = uart.request_stop()
        report.stop_command_id = command_id
        deadline = uart.command_deadline(command_id)
        log.info("Shutdown STOP requested command_id=%s deadline=%s", command_id, deadline)
        if deadline is None:
            raise RuntimeError("stop_result_missing")
        while True:
            result = uart.stop_result(command_id)
            if result is None:
                raise RuntimeError("stop_result_missing")
            report.stop_seq = result["seq"]
            report.last_ack = ("ACK_MOTOR" if result["state"] == "executed" else
                               "ACK_UART" if result["frame_ack"] else None)
            if result["state"] in ("executed", "failed", "unconfirmed"):
                report.stop_result = result["state"]
                if result["state"] != "executed":
                    report.record_failure("stop", result["error"] or result["state"])
                log.info("Shutdown STOP result=%s last_ack=%s error=%s",
                         report.stop_result, report.last_ack, result["error"])
                return
            if time.monotonic() >= deadline:
                # stop_result() expires the command at its original deadline.
                continue
            fault = uart.runtime_failure()
            if fault is not None:
                report.record_failure("uart_task", fault)
            elif http_thread is not None and not http_thread.is_alive():
                report.record_failure("http_task", "http_server_stopped")
            elif report.failure_stage is None:
                uart.alive()
            time.sleep(min(STOP_WAIT_STEP, max(0, deadline - time.monotonic())))
    except (OSError, RuntimeError) as exc:
        report.stop_result = "not_sent" if report.stop_command_id is None else "unconfirmed"
        report.record_failure("stop", str(exc))
        log.error("Shutdown STOP unavailable: %s", exc)


def write_shutdown_summary(report: ShutdownReport, uart, summary_log, path: Path) -> None:
    """Called after the UART context closes; always close the summary file."""
    report.uart_closed = uart is not None and not uart.is_open
    if report._started_at is not None:
        report.elapsed_ms = int((time.monotonic() - report._started_at) * 1000)
    line = report.log_line()
    try:
        summary_log.write(line + "\n")
    finally:
        summary_log.close()
    log.info("Shutdown summary file=%s %s", path, line)

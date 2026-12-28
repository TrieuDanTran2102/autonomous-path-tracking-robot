"""Measures how the rear wheels stop after `stop`, `ramp stop`, `coast` or `brake`.

Both the start (the firmware's "command accepted" line) and the end (the encoder totals)
use the STM32 timestamp, so USB, GUI and operator delays do not count. The firmware logs
the totals every 100 ms, hence the stop time is an interval, not a single number; the
angle a wheel still rolled does not depend on that period and compares better.
Only the rear wheels have encoders.
"""

from __future__ import annotations

from dataclasses import dataclass
import re

ACCEPTED_RE = re.compile(r"\[\s*(\d+)\]\s+INFO:\s+command accepted:\s+([a-z ]+)", re.IGNORECASE)
STOP_COMMANDS = ("stop", "ramp stop", "coast", "brake")
WHEELS = ("RL", "RR")
STILL_COUNTS = 2          # encoder jitter of a standing wheel per report
STILL_REPORTS = 3         # this many quiet reports in a row mean "stopped"
MIN_MOVING_RPM = 20.0     # slower than this when the command arrives: nothing to measure
TIMEOUT_MS = 5000


@dataclass(frozen=True)
class WheelStop:
    earliest_s: float     # the wheel stopped between these two times after the command
    latest_s: float
    rolled_deg: float     # wheel rotation after the command
    start_rpm: float


@dataclass(frozen=True)
class StopResult:
    command: str
    wheels: dict[str, WheelStop]

    def text(self) -> str:
        return f"{self.command}: " + " | ".join(
            f"{name} {stop.earliest_s:.2f}-{stop.latest_s:.2f} s, rolled {stop.rolled_deg:.0f} deg"
            f" (from {stop.start_rpm:.0f} rpm)" for name, stop in self.wheels.items())


class StopTimer:
    def __init__(self, counts_per_rev: float) -> None:
        self._counts_per_rev = counts_per_rev
        self.reset()

    def reset(self) -> None:
        self._previous: tuple[int, tuple[int, int]] | None = None    # newest (ms, totals)
        self._rates = (0.0, 0.0)                                     # counts per ms
        self._cancel()

    def _cancel(self) -> None:
        self._command: str | None = None

    def line(self, text: str) -> str | None:
        """Feed every console line; returns a message when a running measurement is dropped."""
        match = ACCEPTED_RE.search(text)
        if match is None:
            return None
        at, command = int(match[1]), match[2].strip().lower()
        dropped = None
        if self._command is not None:
            dropped = f"Stop test '{self._command}' dropped: '{command}' came before the wheels stopped"
            self._cancel()
        if command in STOP_COMMANDS and self._previous is not None:
            self._begin(command, at)
        return dropped

    def _begin(self, command: str, at: int) -> None:
        last_ms, totals = self._previous
        rpm = [abs(rate) * 60_000.0 / self._counts_per_rev for rate in self._rates]
        if max(rpm) < MIN_MOVING_RPM or not 0 <= at - last_ms <= 1000:
            return
        self._command, self._at, self._start_rpm = command, at, rpm
        # Where each wheel was at the command: its last total plus its speed until then.
        self._start_counts = [total + rate * (at - last_ms)
                              for total, rate in zip(totals, self._rates)]
        self._moving = [(at, at), (at, at)]      # last report interval with motion
        self._quiet = [0, 0]

    def sample(self, at: int, rl_total: int, rr_total: int) -> StopResult | str | None:
        """Feed every encoder report; returns a result, a failure message or None."""
        previous, totals = self._previous, (rl_total, rr_total)
        self._previous = (at, totals)
        if previous is None or at <= previous[0]:      # first report, or the STM32 restarted
            self._rates = (0.0, 0.0)
            self._cancel()
            return None
        last_ms, last_totals = previous
        deltas = [new - old for new, old in zip(totals, last_totals)]
        self._rates = tuple(delta / (at - last_ms) for delta in deltas)
        if self._command is None or at <= self._at:
            return None
        for index, delta in enumerate(deltas):
            if abs(delta) > STILL_COUNTS:
                self._moving[index] = (max(last_ms, self._at), at)
                self._quiet[index] = 0
            else:
                self._quiet[index] += 1
        if min(self._quiet) >= STILL_REPORTS:
            result = StopResult(self._command, {
                name: WheelStop((self._moving[i][0] - self._at) / 1000.0,
                                (self._moving[i][1] - self._at) / 1000.0,
                                abs(totals[i] - self._start_counts[i]) * 360.0
                                / self._counts_per_rev,
                                self._start_rpm[i])
                for i, name in enumerate(WHEELS)})
            self._cancel()
            return result
        if at - self._at > TIMEOUT_MS:
            message = f"Stop test '{self._command}': wheels still turning after {TIMEOUT_MS / 1000:g} s"
            self._cancel()
            return message
        return None


def summary(results: list[StopResult]) -> str:
    """One line per command: number of runs and the mean of both rear wheels."""
    lines = []
    for command in STOP_COMMANDS:
        stops = [stop for result in results if result.command == command
                 for stop in result.wheels.values()]
        if not stops:
            continue
        runs = sum(result.command == command for result in results)
        def mean(name: str) -> float:
            return sum(getattr(stop, name) for stop in stops) / len(stops)
        lines.append(f"{command} (x{runs}): {mean('earliest_s'):.2f}-{mean('latest_s'):.2f} s, "
                     f"rolled {mean('rolled_deg'):.0f} deg")
    return "   |   ".join(lines)

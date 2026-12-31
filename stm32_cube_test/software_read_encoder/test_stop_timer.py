"""Stop-time measurement on synthetic firmware lines (100 ms encoder reports)."""

import unittest

from stop_timer import StopResult, StopTimer, summary

CPR = 2142.0


def drive(command, stop_after_ms, *, rpm=300.0, at=1530, extra=(), end=4000):
    """Wheels turn at constant speed, then slow down evenly and stand after stop_after_ms."""
    timer, out = StopTimer(CPR), []
    rate = rpm * CPR / 60_000.0

    def position(t):
        if t <= at:
            return rate * t
        s = min(t - at, stop_after_ms)
        return rate * at + (rate * (s - s * s / (2 * stop_after_ms)) if stop_after_ms else 0.0)

    events = sorted([(at, f"[{at:>10}] INFO: command accepted: {command}"), *extra])
    for t in range(1000, end, 100):
        while events and events[0][0] <= t:
            out.append(timer.line(events.pop(0)[1]))
        out.append(timer.sample(t, round(-position(t)), round(position(t))))
    return [item for item in out if item is not None]


class StopTimerTests(unittest.TestCase):
    def test_the_true_stop_time_lies_in_the_interval(self):
        for true_ms in (40, 120, 260, 450):
            with self.subTest(true_ms=true_ms):
                (result,) = drive("brake", true_ms)
                self.assertEqual(result.command, "brake")
                for stop in result.wheels.values():
                    # The last counts of a slowing wheel are below the jitter limit.
                    self.assertLessEqual(stop.earliest_s, true_ms / 1000)
                    self.assertGreaterEqual(stop.latest_s, true_ms / 1000 - 0.03)
                    self.assertLessEqual(stop.latest_s - stop.earliest_s, 0.1 + 1e-9)

    def test_rolled_angle(self):
        (result,) = drive("ramp stop", 400)
        # 300 rpm = 1800 deg/s, evenly to zero in 0.4 s: 360 deg
        for stop in result.wheels.values():
            self.assertAlmostEqual(stop.rolled_deg, 360, delta=3)
            self.assertAlmostEqual(stop.start_rpm, 300, delta=3)

    def test_the_firmware_stop_text_is_recognised(self):
        (result,) = drive("stop; all wheels disabled", 200)
        self.assertEqual(result.command, "stop")

    def test_standing_wheels_are_not_measured(self):
        self.assertEqual(drive("stop", 200, rpm=0), [])

    def test_motion_commands_do_not_start_a_test(self):
        self.assertEqual(drive("rotate left", 200), [])

    def test_a_new_command_drops_the_running_test(self):
        out = drive("brake", 400, extra=((1700, "[      1700] INFO: command accepted: forward"),))
        self.assertEqual(len(out), 1)
        self.assertIn("dropped", out[0])

    def test_wheels_that_never_stop_are_reported(self):
        (message,) = drive("coast", 60_000, end=9000)
        self.assertIn("still turning", message)

    def test_an_stm32_restart_drops_the_test(self):
        timer = StopTimer(CPR)
        timer.sample(1000, 0, 0)
        timer.sample(1100, 1000, 1000)
        timer.line("[      1110] INFO: command accepted: brake")
        for t in range(0, 1000, 100):
            self.assertIsNone(timer.sample(t, 0, 0))

    def test_summary_averages_each_command(self):
        text = summary([drive("brake", 100)[0], drive("brake", 100)[0], drive("ramp stop", 400)[0]])
        self.assertIn("brake (x2)", text)
        self.assertLess(text.index("ramp stop"), text.index("brake (x2)"))


if __name__ == "__main__":
    unittest.main()

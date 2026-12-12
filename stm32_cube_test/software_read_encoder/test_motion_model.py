"""Representative firmware log and state transition checks (no GUI required)."""

import unittest

from motion_model import RobotState, WHEELS, wheel_factors


class MotionModelTests(unittest.TestCase):
    def test_square_route_logs_update_motion_display(self):
        robot = RobotState()
        robot.connection(True)
        robot.ingest("[100] INFO: route square started: forward=10000 ms, turn=1000 ms, pause=500 ms", 1.0)
        self.assertEqual(robot.mode, "forward")
        robot.ingest("[101] INFO: route square: side 1/4 complete; stopped", 1.1)
        self.assertEqual(robot.mode, "stop")
        robot.ingest("[102] INFO: route square: rotate right, duration=1000 ms", 1.2)
        self.assertEqual(robot.mode, "rotate right")
        robot.ingest("[103] INFO: route square: turn complete; stopped", 1.3)
        self.assertEqual(robot.mode, "stop")
        robot.ingest("[104] INFO: route status: square forward, side=2/4, turn=1000 ms", 1.4)
        self.assertEqual(robot.mode, "forward")
        robot.ingest("[105] INFO: route stopped by command; all wheels disabled", 1.5)
        self.assertEqual(robot.mode, "stop")

    def test_each_firmware_motion_ack(self):
        commands = (
            "start", "start left", "start right", "start front left",
            "start front right", "start group left", "start group right",
            "forward", "reverse", "turn left", "turn right",
            "rotate left", "rotate right", "stop",
            "coast", "brake", "ramp stop",
        )
        robot = RobotState()
        robot.connection(True)
        for command in commands:
            robot.sent(command, 1.0)
            self.assertEqual(robot.status, "COMMAND PENDING")
            robot.ingest(f"[    421086] INFO: command accepted: {command}; all wheels disabled", 1.1)
            self.assertEqual(robot.mode, command)
            self.assertEqual(robot.status,
                             "RAMPING TO STOP" if command == "ramp stop" else "LIVE")
            self.assertIsNone(robot.pending)

    def test_firmware_ack_suffixes_and_duty(self):
        robot = RobotState()
        robot.connection(True)
        robot.ingest("[ 200] INFO: command accepted: start left, duty=95%", 1.0)
        self.assertEqual(robot.mode, "start left")
        robot.ingest("[ 201] INFO: duty updated: rl=66%", 1.1)
        self.assertEqual(robot.effective("RL"), 66)
        robot.ingest("[ 202] INFO: duties: FL=90%, FR=80%, RL=70%, RR=60%", 1.2)
        self.assertEqual(robot.duties, dict(zip(WHEELS, (90, 80, 70, 60))))
        robot.ingest("[ 203] INFO: command accepted: turn left", 1.3)
        self.assertEqual(robot.effective("RL"), 56)
        self.assertEqual(robot.effective("FR"), 80)

    def test_pending_timeout_disconnect_reset_and_sensor_age(self):
        robot = RobotState()
        robot.connection(True)
        robot.sent("forward", 1.0)
        robot.tick(2.01)
        self.assertEqual(robot.status, "NO ACK")
        self.assertEqual(robot.mode, "stop")
        robot.ingest("[ 5000] INFO: command accepted: forward", 2.1)
        robot.encoder(120, -80, 2.2)
        self.assertEqual(robot.encoder_status(2.5), "MEASURED")
        self.assertEqual(robot.encoder_status(3.3), "STALE / NO SENSOR DATA")
        self.assertTrue(robot.ingest("[ 100] INFO: encoder rear: RL total=0, period=0; RR total=0, period=0", 3.4))
        self.assertEqual(robot.mode, "stop")
        self.assertEqual(robot.status, "UNKNOWN / WAITING")
        robot.connection(False)
        self.assertEqual(robot.status, "DISCONNECTED")

    def test_commanded_wheel_signs(self):
        self.assertEqual(wheel_factors("rotate left"),
                         {"FL": -1, "FR": 1, "RL": -1, "RR": 1})
        self.assertEqual(wheel_factors("turn right"),
                         {"FL": 1, "FR": 0.8, "RL": 1, "RR": 0.8})
        self.assertEqual(wheel_factors("stop"), dict.fromkeys(WHEELS, 0.0))

    def test_limit_and_ramped_stop_logs(self):
        robot = RobotState()
        robot.connection(True)
        robot.ingest("[ 100] INFO: command accepted: forward", 1.0)
        robot.ingest("[ 101] INFO: limit updated: 30%", 1.01)
        self.assertEqual(robot.pwm_limit, 30)
        self.assertEqual(robot.effective("FL"), 30)
        robot.ingest("[ 102] INFO: command accepted: ramp stop", 1.1)
        self.assertEqual(robot.status, "RAMPING TO STOP")
        self.assertAlmostEqual(robot.effective("FL", 1.15), 15)
        self.assertEqual(robot.effective("FL", 1.25), 0)
        robot.ingest("[ 500] INFO: ramp stop complete; coast", 1.5)
        self.assertEqual(robot.mode, "coast")
        self.assertEqual(robot.effective("FL"), 0)
        robot.ingest("[ 501] INFO: limit: 100%", 1.6)
        self.assertEqual(robot.pwm_limit, 100)

    def test_pi_period_log(self):
        robot = RobotState()
        robot.connection(True)
        self.assertEqual(robot.pi_period_ms, 10)
        robot.ingest("[ 100] INFO: pi period updated: 20 ms", 1.0)
        self.assertEqual(robot.pi_period_ms, 20)
        robot.ingest("[ 101] INFO: pi period: 15 ms", 1.1)
        self.assertEqual(robot.pi_period_ms, 15)
        robot.ingest("[ 102] INFO: pi period updated: 101 ms", 1.2)
        self.assertEqual(robot.pi_period_ms, 15)

    def test_p_controller_logs_and_telemetry(self):
        robot = RobotState()
        robot.connection(True)
        robot.ingest("[ 100] INFO: p target updated: L_x10=1200,R_x10=-800", 1.0)
        robot.ingest("[ 101] INFO: p gain updated: L_x10000=80,R_x10000=100", 1.1)
        robot.ingest("[ 101] INFO: pi gain updated: L_x100000=50,R_x100000=75", 1.1)
        self.assertEqual(robot.p_targets_rpm, {"L": 120.0, "R": -80.0})
        self.assertEqual(robot.p_gains, {"L": 0.008, "R": 0.01})
        self.assertEqual(robot.ki_gains, {"L": 0.0005, "R": 0.00075})
        robot.ingest("[ 101] INFO: pi gain: L_x100000=10,R_x100000=20", 1.1)
        self.assertEqual(robot.ki_gains, {"L": 0.0001, "R": 0.0002})
        robot.ingest("[ 102] INFO: p enabled; PWM starts at zero and is ramp-limited", 1.2)
        robot.ingest("[ 200] INFO: encoder rear: RL total=0, period=0, p_enabled=1,p_l_pwm_pct=35,p_r_pwm_pct=-25; RR total=0, period=0", 1.3)
        self.assertTrue(robot.p_enabled)
        self.assertEqual(robot.mode, "p control")
        self.assertEqual(robot.effective("RL"), 35)
        self.assertEqual(robot.effective("FR"), -25)
        robot.ingest("[ 201] INFO: p disabled; motors stopped", 1.4)
        self.assertFalse(robot.p_enabled)
        self.assertEqual(robot.mode, "stop")


if __name__ == "__main__":
    unittest.main()

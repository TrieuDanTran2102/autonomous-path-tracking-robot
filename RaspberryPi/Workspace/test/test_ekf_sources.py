"""Bộ lọc vị trí: wheel speed, missing sources, the pose gate and recovery (synthetic data)."""

import math
import unittest

from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_core import (POSE_ACCEPTED, POSE_REINITIALIZED, POSE_REJECTED,
                                   PositionFilter, wrap_angle)


def started(config=None, heading=0.0):
    # these tests feed forward-positive speeds, so they use wheel_sign=+1 unless told otherwise
    ekf = PositionFilter(EkfConfig(wheel_sign=1.0) if config is None else config)
    ekf.update_pose(0.0, 0.0, heading, at=0.0)
    return ekf


class WheelSpeedTest(unittest.TestCase):
    def test_the_default_reads_negative_telemetry_as_driving_forward(self):
        # TEMPORARY convention: the rear encoders read negative when the robot drives forward
        self.assertEqual(EkfConfig().wheel_sign, -1.0)
        ekf = started(EkfConfig())
        for step in range(1, 11):
            ekf.update_wheel_speed(-0.18, -0.22, at=step * 0.2)
        self.assertAlmostEqual(ekf.estimate(now=2.0).v_mps, 0.20, delta=0.01)

    def test_a_positive_wheel_sign_reads_positive_telemetry_as_forward(self):
        ekf = started(EkfConfig(wheel_sign=1.0))
        for step in range(1, 11):
            ekf.update_wheel_speed(0.2, 0.2, at=step * 0.2)
        self.assertAlmostEqual(ekf.estimate(now=2.0).v_mps, 0.20, delta=0.01)

    def test_the_mean_of_the_rear_wheels_pulls_v_to_the_measured_speed(self):
        ekf = started()
        for step in range(1, 11):
            ekf.update_wheel_speed(0.18, 0.22, at=step * 0.2)
        self.assertAlmostEqual(ekf.estimate(now=2.0).v_mps, 0.20, delta=0.01)

    def test_a_forward_speed_moves_the_estimate_along_the_heading(self):
        ekf = started(heading=math.pi / 2)
        ekf.update_yaw_rate(0.0, at=0.0)
        for step in range(1, 11):
            t = step * 0.2
            ekf.update_wheel_speed(0.2, 0.2, at=t)
            ekf.update_yaw_rate(0.0, at=t)
        e = ekf.estimate(now=2.0)
        self.assertAlmostEqual(e.x_m, 0.0, delta=0.02)
        self.assertGreater(e.y_m, 0.25)            # about 0.2 m/s for 2 s, minus the ramp-up

    def test_the_wheels_do_not_turn_the_heading(self):
        ekf = started()
        ekf.update_yaw_rate(0.0, at=0.0)
        for step in range(1, 11):
            t = step * 0.2
            ekf.update_wheel_speed(0.1, 0.3, at=t)   # very different wheels, as if turning
            ekf.update_yaw_rate(0.0, at=t)
        self.assertAlmostEqual(ekf.estimate(now=2.0).heading_rad, 0.0, places=6)

    def test_a_hard_turn_trusts_the_wheel_speed_less(self):
        def v_after_one_update(gz):
            ekf = started()
            ekf.update_yaw_rate(gz, at=0.0)
            ekf.update_wheel_speed(0.3, 0.3, at=0.1)
            return ekf.estimate(now=0.1).v_mps
        self.assertLess(v_after_one_update(1.2), v_after_one_update(0.0))

    def test_non_finite_wheel_speeds_are_ignored(self):
        ekf = started()
        ekf.update_wheel_speed(math.nan, 0.2, at=0.1)
        ekf.update_wheel_speed(0.2, math.inf, at=0.2)
        self.assertEqual(ekf.estimate(now=0.2).v_mps, 0.0)


class MissingSourcesTest(unittest.TestCase):
    def test_source_flags_follow_the_age_of_each_source(self):
        ekf = started()
        ekf.update_yaw_rate(0.1, at=0.0)
        ekf.update_wheel_speed(0.1, 0.1, at=0.0)
        fresh = ekf.estimate(now=0.1)
        self.assertEqual((fresh.gyro_ok, fresh.wheel_ok, fresh.camera_ok), (True, True, True))
        stale = ekf.estimate(now=1.1)
        self.assertEqual((stale.gyro_ok, stale.wheel_ok, stale.camera_ok), (False, False, False))

    def test_without_gz_the_heading_is_held_not_jumped(self):
        ekf = started(heading=0.3)
        ekf.update_yaw_rate(0.8, at=0.0)
        ekf.predict(0.5)                                  # one gz sample is held only 0.2 s
        held = ekf.estimate(now=0.5).heading_rad
        self.assertLess(held, 0.3 + 0.8 * 0.3)            # it did not keep turning for 0.5 s
        ekf.predict(2.0)                                  # gz stays silent: heading is held
        self.assertAlmostEqual(ekf.estimate(now=2.0).heading_rad, held, places=9)

    def test_losing_gz_widens_the_heading_uncertainty(self):
        ekf = started()
        ekf.update_yaw_rate(0.0, at=0.0)
        ekf.predict(0.2)
        with_gyro = ekf.sigma()[2]
        ekf.predict(1.2)                                  # a second without gz
        self.assertGreater(ekf.sigma()[2], with_gyro * 3)

    def test_gz_returning_after_a_gap_is_used_again(self):
        ekf = started()
        ekf.update_yaw_rate(0.0, at=0.0)
        ekf.predict(1.0)
        for step in range(0, 26):                         # gz is back, 50 Hz, 0.5 s
            ekf.update_yaw_rate(0.5, at=1.0 + step * 0.02)
        ekf.predict(1.5)
        self.assertAlmostEqual(ekf.estimate(now=1.5).heading_rad, 0.25, delta=0.02)

    def test_without_wheel_speed_v_is_held_and_its_uncertainty_grows(self):
        ekf = started()
        for step in range(1, 6):
            ekf.update_wheel_speed(0.2, 0.2, at=step * 0.1)
        v_before = ekf.estimate(now=0.5).v_mps
        sigma_before = ekf.sigma()[3]
        ekf.predict(3.0)                                  # wheel telemetry went silent
        self.assertAlmostEqual(ekf.estimate(now=3.0).v_mps, v_before, places=6)
        self.assertGreater(ekf.sigma()[3], sigma_before * 2)

    def test_without_the_camera_the_filter_only_predicts(self):
        ekf = started()
        for step in range(0, 26):
            ekf.update_yaw_rate(0.2, at=step * 0.02)
        ekf.predict(0.5)
        e = ekf.estimate(now=0.5)
        self.assertAlmostEqual(e.heading_rad, 0.1, delta=0.01)
        self.assertEqual(e.camera_age_ms, 500)


class UsableTest(unittest.TestCase):
    def test_usable_flips_at_the_camera_age_limit(self):
        ekf = started(EkfConfig(pose_max_age_ms=1000))
        self.assertTrue(ekf.estimate(now=1.0).usable)
        self.assertFalse(ekf.estimate(now=1.001).usable)

    def test_an_unusable_estimate_is_still_reported(self):
        ekf = started()
        e = ekf.estimate(now=5.0)
        self.assertFalse(e.usable)
        self.assertEqual((e.x_m, e.y_m), (0.0, 0.0))
        self.assertEqual(e.camera_age_ms, 5000)

    def test_an_accepted_camera_pose_makes_it_usable_again(self):
        ekf = started()
        ekf.update_pose(0.0, 0.0, 0.0, at=5.0)
        self.assertTrue(ekf.estimate(now=5.2).usable)

    def test_a_rejected_pose_does_not_refresh_the_camera_age(self):
        ekf = started()
        self.assertEqual(ekf.update_pose(5.0, 5.0, 2.0, at=0.9), POSE_REJECTED)
        self.assertFalse(ekf.estimate(now=1.5).usable)


class GateAndRecoveryTest(unittest.TestCase):
    def test_a_wild_pose_is_rejected_and_leaves_the_estimate_alone(self):
        ekf = started()
        before = ekf.estimate(now=0.05)
        self.assertEqual(ekf.update_pose(3.0, -4.0, 2.5, at=0.05), POSE_REJECTED)
        after = ekf.estimate(now=0.05)
        self.assertEqual((after.x_m, after.y_m, after.heading_rad),
                         (before.x_m, before.y_m, before.heading_rad))

    def test_a_good_pose_between_bad_ones_resets_the_count(self):
        ekf = started(EkfConfig(gate_reset_count=3))
        t = 0.0
        for _ in range(2):
            t += 0.03
            self.assertEqual(ekf.update_pose(3.0, 3.0, 2.0, at=t), POSE_REJECTED)
        t += 0.03
        self.assertEqual(ekf.update_pose(0.0, 0.0, 0.0, at=t), POSE_ACCEPTED)
        for _ in range(2):
            t += 0.03
            self.assertEqual(ekf.update_pose(3.0, 3.0, 2.0, at=t), POSE_REJECTED)
        self.assertEqual(ekf.reinitializations, 0)

    def test_five_rejected_poses_in_a_row_reinitialise_from_the_camera(self):
        ekf = started()
        outcomes = [ekf.update_pose(2.0, 1.0, -1.0, at=0.05 * n) for n in range(1, 6)]
        self.assertEqual(outcomes, [POSE_REJECTED] * 4 + [POSE_REINITIALIZED])
        e = ekf.estimate(now=0.25)
        self.assertEqual((e.x_m, e.y_m, e.heading_rad, e.v_mps), (2.0, 1.0, -1.0, 0.0))
        self.assertEqual(ekf.reinitializations, 1)
        self.assertTrue(e.usable)

    def test_after_recovery_the_next_pose_near_the_new_state_is_accepted(self):
        ekf = started()
        for n in range(1, 6):
            ekf.update_pose(2.0, 1.0, -1.0, at=0.05 * n)
        self.assertEqual(ekf.update_pose(2.01, 1.0, -1.0, at=0.3), POSE_ACCEPTED)

    def test_a_filter_that_drifted_during_a_long_outage_recovers(self):
        """Gyro-only for a long outage lets the estimate wander; the camera must win back."""
        ekf = started()
        ekf.update_yaw_rate(0.4, at=0.0)
        ekf.update_wheel_speed(0.3, 0.3, at=0.0)
        for step in range(1, 51):
            t = step * 0.02
            ekf.update_yaw_rate(0.4, at=t)
            ekf.update_wheel_speed(0.3, 0.3, at=t)       # camera silent for 1 s
        ekf.predict(60.0)                                # then a very long silence
        t = 60.0
        accepted = None
        for _ in range(8):
            t += 0.03
            accepted = ekf.update_pose(1.0, 0.5, 0.2, at=t)
        e = ekf.estimate(now=t)
        self.assertAlmostEqual(e.x_m, 1.0, delta=0.05)
        self.assertAlmostEqual(e.y_m, 0.5, delta=0.05)
        self.assertLess(abs(wrap_angle(e.heading_rad - 0.2)), 0.05)
        self.assertIn(accepted, (POSE_ACCEPTED, POSE_REINITIALIZED))

    def test_the_estimate_survives_a_long_gap_in_events(self):
        ekf = started()
        ekf.update_yaw_rate(0.3, at=0.0)
        ekf.predict(30.0)
        e = ekf.estimate(now=30.0)
        self.assertTrue(all(math.isfinite(value) for value in (e.x_m, e.y_m, e.heading_rad)))


if __name__ == "__main__":
    unittest.main()

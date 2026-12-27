"""Bộ lọc vị trí core: gz prediction and camera updates, on synthetic data (no I/O, no clock)."""

import math
import unittest

from robot_pi.ekf.ekf_config import EkfConfig
from robot_pi.ekf.ekf_core import (POSE_ACCEPTED, PositionFilter, wrap_angle)


def angle_error(a, b):
    return abs(wrap_angle(a - b))


class StartupTest(unittest.TestCase):
    def test_there_is_no_estimate_before_the_first_camera_pose(self):
        ekf = PositionFilter()
        ekf.update_yaw_rate(0.3, at=1.0)
        ekf.update_wheel_speed(0.2, 0.2, at=1.0)
        self.assertIsNone(ekf.estimate(now=2.0))
        self.assertIsNone(ekf.sigma())

    def test_the_first_pose_starts_the_filter_at_that_pose_with_zero_speed(self):
        ekf = PositionFilter()
        ekf.update_pose(1.0, 2.0, 0.5, at=10.0)
        estimate = ekf.estimate(now=10.0)
        self.assertEqual((estimate.x_m, estimate.y_m, estimate.heading_rad, estimate.v_mps),
                         (1.0, 2.0, 0.5, 0.0))
        self.assertTrue(estimate.usable)

    def test_the_first_pose_sets_the_covariance_from_the_pose_noise(self):
        config = EkfConfig(pose_xy_noise_m=0.04, pose_heading_noise_rad=0.1)
        ekf = PositionFilter(config)
        ekf.update_pose(0.0, 0.0, 0.0, at=0.0)
        sx, sy, st, _ = ekf.sigma()
        self.assertAlmostEqual(sx, 0.04)
        self.assertAlmostEqual(sy, 0.04)
        self.assertAlmostEqual(st, 0.1)

    def test_a_non_finite_pose_is_ignored(self):
        ekf = PositionFilter()
        ekf.update_pose(math.nan, 0.0, 0.0, at=0.0)
        ekf.update_pose(0.0, math.inf, 0.0, at=0.0)
        self.assertIsNone(ekf.estimate(now=0.0))


class GyroPredictionTest(unittest.TestCase):
    def feed_gz(self, ekf, rate, start, seconds, hz=50):
        t = start
        ekf.update_yaw_rate(rate, at=t)                  # gz acts from the moment it arrives
        for _ in range(int(seconds * hz)):
            t += 1.0 / hz
            ekf.update_yaw_rate(rate, at=t)
        ekf.predict(t)
        return t

    def test_a_stationary_robot_with_zero_gz_stays_put(self):
        ekf = PositionFilter()
        ekf.update_pose(1.0, 2.0, 0.5, at=0.0)
        self.feed_gz(ekf, 0.0, 0.0, 2.0)
        e = ekf.estimate(now=2.0)
        self.assertAlmostEqual(e.x_m, 1.0, places=6)
        self.assertAlmostEqual(e.y_m, 2.0, places=6)
        self.assertAlmostEqual(e.heading_rad, 0.5, places=6)

    def test_heading_follows_gz_while_the_camera_is_silent(self):
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 0.2, at=0.0)
        t = self.feed_gz(ekf, 0.5, 0.0, 1.0)            # 0.5 rad/s for 1 s, no camera
        self.assertAlmostEqual(ekf.estimate(now=t).heading_rad, 0.2 + 0.5, places=2)

    def test_heading_stays_continuous_across_a_gap_in_the_camera(self):
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 0.0, at=0.0)
        previous, worst_jump = 0.0, 0.0
        t = 0.0
        for step in range(1, 76):                        # 1.5 s of gz only, 0.4 rad/s
            t = step * 0.02
            ekf.update_yaw_rate(0.4, at=t)
            heading = ekf.estimate(now=t).heading_rad
            worst_jump = max(worst_jump, abs(heading - previous))
            previous = heading
        self.assertLess(worst_jump, 0.4 * 0.02 * 1.5)    # never more than one step of gz

    def test_the_heading_wraps_through_pi_without_a_jump(self):
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 3.1, at=0.0)
        t = self.feed_gz(ekf, 0.5, 0.0, 1.0)
        heading = ekf.estimate(now=t).heading_rad
        self.assertTrue(-math.pi < heading <= math.pi)
        self.assertLess(angle_error(heading, 3.1 + 0.5), 0.02)

    def test_a_camera_pose_across_the_wrap_does_not_pull_the_wrong_way(self):
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 3.1, at=0.0)
        self.assertEqual(ekf.update_pose(0.0, 0.0, -3.1, at=0.05), POSE_ACCEPTED)
        self.assertLess(angle_error(ekf.estimate(now=0.05).heading_rad, 3.1), 0.1)

    def test_a_negative_gyro_sign_reverses_the_turn(self):
        ekf = PositionFilter(EkfConfig(gyro_sign=-1.0))
        ekf.update_pose(0.0, 0.0, 0.0, at=0.0)
        t = self.feed_gz(ekf, 0.5, 0.0, 1.0)
        self.assertAlmostEqual(ekf.estimate(now=t).heading_rad, -0.5, places=2)


class CameraCorrectionTest(unittest.TestCase):
    def run_with_gyro_bias(self, camera_hz):
        """Truth is stationary at heading 0; gz reads a constant bias of 0.05 rad/s."""
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 0.0, at=0.0)
        worst = 0.0
        for step in range(1, 301):                       # 6 s at 50 Hz
            t = step * 0.02
            ekf.update_yaw_rate(0.05, at=t)
            if camera_hz and step % int(50 / camera_hz) == 0:
                ekf.update_pose(0.0, 0.0, 0.0, at=t)
            worst = max(worst, angle_error(ekf.estimate(now=t).heading_rad, 0.0))
        return worst

    def test_the_camera_keeps_the_heading_near_the_truth_when_gz_is_biased(self):
        with_camera = self.run_with_gyro_bias(camera_hz=10)
        without_camera = self.run_with_gyro_bias(camera_hz=0)
        self.assertLess(with_camera, 0.05)
        self.assertGreater(without_camera, 0.25)         # 0.05 rad/s for 6 s drifts 0.3 rad

    def test_a_pose_pulls_a_displaced_estimate_toward_the_camera(self):
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 0.0, at=0.0)
        for step in range(1, 11):
            ekf.update_pose(0.05, -0.03, 0.04, at=step * 0.03)
        e = ekf.estimate(now=0.3)
        self.assertAlmostEqual(e.x_m, 0.05, delta=0.01)
        self.assertAlmostEqual(e.y_m, -0.03, delta=0.01)
        self.assertAlmostEqual(e.heading_rad, 0.04, delta=0.01)

    def test_a_late_event_is_applied_at_the_filters_own_time(self):
        ekf = PositionFilter()
        ekf.update_pose(0.0, 0.0, 0.0, at=5.0)
        ekf.update_yaw_rate(0.4, at=4.0)                 # older than the filter: no rewind
        self.assertEqual(ekf.estimate(now=5.0).heading_rad, 0.0)


if __name__ == "__main__":
    unittest.main()

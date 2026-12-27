"""PathFollower: wheel signs, hysteresis, waypoint switching and the stop reasons."""

import math
import unittest

from robot_pi.follower.follower_config import FollowerConfig, load_follower_config
from robot_pi.follower.path_follower import DRIVE, TURN, PathFollower

CFG = FollowerConfig(enabled=True)


def follower(points, config=CFG):
    return PathFollower(points, config, start_time=0.0)


class WheelSignTest(unittest.TestCase):
    def test_target_on_the_left_rotates_counter_clockwise(self):
        command = follower([(0.0, 1.0)]).step(0.0, 0.0, 0.0, 0.1)
        self.assertEqual(command.mode, TURN)
        self.assertLess(command.left, 0)
        self.assertGreater(command.right, 0)

    def test_target_on_the_right_rotates_clockwise(self):
        command = follower([(0.0, -1.0)]).step(0.0, 0.0, 0.0, 0.1)
        self.assertGreater(command.left, 0)
        self.assertLess(command.right, 0)

    def test_target_ahead_drives_forward_with_both_sides(self):
        command = follower([(1.0, 0.0)]).step(0.0, 0.0, 0.0, 0.1)
        self.assertEqual(command.mode, DRIVE)
        self.assertEqual((command.left, command.right), (CFG.drive_percent, CFG.drive_percent))

    def test_small_left_error_while_driving_speeds_up_the_right_side(self):
        command = follower([(1.0, 0.1)]).step(0.0, 0.0, 0.0, 0.1)
        self.assertEqual(command.mode, DRIVE)
        self.assertGreater(command.right, command.left)
        self.assertLessEqual(command.right - command.left, 2 * CFG.steer_max_percent)

    def test_signs_and_swap_from_the_config(self):
        config = FollowerConfig(enabled=True, left_sign=-1, swap_sides=True)
        command = follower([(0.0, 1.0)], config).step(0.0, 0.0, 0.0, 0.1)
        base = follower([(0.0, 1.0)]).step(0.0, 0.0, 0.0, 0.1)
        self.assertEqual((command.left, command.right), (base.right, -base.left))

    def test_no_command_exceeds_the_cap(self):
        config = FollowerConfig(enabled=True, drive_percent=20, turn_percent=20, max_percent=20,
                                steer_max_percent=10)
        path = follower([(1.0, 0.3)], config)
        for heading in (0.0, 0.2, -0.2, 2.5):
            command = path.step(0.0, 0.0, heading, 0.1)
            self.assertLessEqual(max(abs(command.left), abs(command.right)), 20)


class ModeTest(unittest.TestCase):
    def test_hysteresis_keeps_the_mode_between_the_two_thresholds(self):
        path = follower([(1.0, 0.0)])
        self.assertEqual(path.step(0, 0, math.radians(60), 0.1).mode, TURN)
        self.assertEqual(path.step(0, 0, math.radians(15), 0.2).mode, TURN)
        self.assertEqual(path.step(0, 0, math.radians(5), 0.3).mode, DRIVE)
        self.assertEqual(path.step(0, 0, math.radians(15), 0.4).mode, DRIVE)
        self.assertEqual(path.step(0, 0, math.radians(30), 0.5).mode, TURN)

    def test_slows_down_near_the_waypoint_but_not_below_the_minimum(self):
        path = follower([(1.0, 0.0)])
        far = path.step(0.0, 0.0, 0.0, 0.1)
        near = path.step(0.89, 0.0, 0.0, 0.2)
        self.assertLess(near.left, far.left)
        self.assertGreaterEqual(near.left, CFG.min_percent)

    def test_reaches_waypoints_in_order_then_reports_done(self):
        path = follower([(0.5, 0.0), (0.5, 0.5)])
        self.assertEqual(path.step(0.48, 0.0, 0.0, 0.1).waypoint_index, 1)
        done = path.step(0.5, 0.47, math.pi / 2, 0.2)
        self.assertTrue(done.done)
        self.assertEqual((done.left, done.right), (0, 0))
        self.assertTrue(path.step(0.5, 0.47, math.pi / 2, 0.3).done)

    def test_heading_error_wraps_across_pi(self):
        command = follower([(-1.0, -0.01)]).step(0.0, 0.0, math.radians(179), 0.1)
        self.assertEqual(command.mode, DRIVE)
        self.assertLess(abs(command.heading_error_rad), math.radians(3))


class FaultTest(unittest.TestCase):
    def test_non_finite_pose_faults(self):
        command = follower([(1.0, 0.0)]).step(float("nan"), 0.0, 0.0, 0.1)
        self.assertEqual(command.fault, "invalid_pose")
        self.assertEqual((command.left, command.right), (0, 0))

    def test_a_fault_stays_reported(self):
        path = follower([(1.0, 0.0)])
        path.step(float("nan"), 0.0, 0.0, 0.1)
        self.assertEqual(path.step(0.0, 0.0, 0.0, 0.2).fault, "invalid_pose")

    def test_no_progress_while_driving(self):
        path = follower([(1.0, 0.0)])
        for tick in range(1, 60):
            command = path.step(0.0, 0.0, 0.0, tick * 0.1)
            if command.fault:
                break
        self.assertEqual(command.fault, "no_progress")
        self.assertAlmostEqual(tick * 0.1, CFG.progress_window_s, delta=0.25)

    def test_moving_away_from_the_waypoint(self):
        path = follower([(1.0, 0.0)])
        path.step(0.0, 0.0, 0.0, 0.1)
        self.assertEqual(path.step(-0.2, 0.0, 0.0, 0.2).fault, "moving_away_from_waypoint")

    def test_turning_the_wrong_way(self):
        path = follower([(0.0, 1.0)])
        path.step(0.0, 0.0, 0.0, 0.1)                # error +90 degrees, rotate left
        command = path.step(0.0, 0.0, math.radians(-50), 0.2)
        self.assertEqual(command.fault, "turning_wrong_way")

    def test_mission_timeout(self):
        config = FollowerConfig(enabled=True, mission_timeout_s=1.0)
        self.assertEqual(follower([(1.0, 0.0)], config).step(0, 0, 0, 1.5).fault,
                         "mission_timeout")

    def test_bad_waypoints_are_refused(self):
        with self.assertRaises(ValueError):
            follower([])
        with self.assertRaises(ValueError):
            follower([(float("inf"), 0.0)])


class ConfigTest(unittest.TestCase):
    def test_defaults_are_the_bench_values(self):
        config = load_follower_config({})
        self.assertEqual((config.enabled, config.min_percent, config.drive_percent,
                          config.turn_percent, config.max_percent), (True, 20, 25, 25, 30))

    def test_follower_can_be_switched_off(self):
        self.assertFalse(load_follower_config({"PI_FOLLOWER_ENABLED": "0"}).enabled)

    def test_the_pose_source_is_the_ekf_unless_the_camera_is_chosen(self):
        self.assertEqual(load_follower_config({}).pose_source, "ekf")
        config = load_follower_config({"PI_FOLLOWER_POSE_SOURCE": "camera"})
        self.assertEqual(config.pose_source, "camera")
        with self.assertRaises(ValueError):
            load_follower_config({"PI_FOLLOWER_POSE_SOURCE": "gps"})

    def test_environment_values(self):
        config = load_follower_config({"PI_FOLLOWER_ENABLED": "1",
                                       "PI_FOLLOWER_DRIVE_PERCENT": "22",
                                       "PI_FOLLOWER_GOAL_TOLERANCE_M": "0.1",
                                       "PI_FOLLOWER_LEFT_SIGN": "-1"})
        self.assertEqual((config.enabled, config.drive_percent, config.goal_tolerance_m,
                          config.left_sign), (True, 22, 0.1, -1))

    def test_bad_values_are_refused(self):
        for name, value in (("PI_FOLLOWER_ENABLED", "yes"), ("PI_FOLLOWER_DRIVE_PERCENT", "50"),
                            ("PI_FOLLOWER_MAX_PERCENT", "101"), ("PI_FOLLOWER_LEFT_SIGN", "2"),
                            ("PI_FOLLOWER_GOAL_TOLERANCE_M", "abc"),
                            ("PI_FOLLOWER_TURN_EXIT_DEG", "40")):
            with self.subTest(name=name), self.assertRaises(ValueError):
                load_follower_config({name: value})


if __name__ == "__main__":
    unittest.main()

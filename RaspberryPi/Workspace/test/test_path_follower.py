"""PathFollower: wheel signs, hysteresis, waypoint switching and the stop reasons."""

import math
import unittest

from robot_pi.follower.follower_config import FollowerConfig, load_follower_config
from robot_pi.follower.path_follower import DRIVE, SETTLE, TURN, PathFollower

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


PLAIN = FollowerConfig(enabled=True, turn_coast_deg=0, turn_settle_s=0)   # no early exit, no settle


class ModeTest(unittest.TestCase):
    def test_hysteresis_keeps_the_mode_between_the_two_thresholds(self):
        path = follower([(1.0, 0.0)], PLAIN)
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



def spin(path, start_deg, rate_deg_s, steps, t0=0.1, period=0.1):
    """Feed a heading that turns at a constant rate; returns the commands, one per step."""
    commands = []
    for i in range(steps):
        heading = math.radians(start_deg + rate_deg_s * period * i)
        commands.append(path.step(0.0, 0.0, heading, t0 + period * i))
    return commands


class CoastExitTest(unittest.TestCase):
    """Leaving TURN early by the coast that still follows the stop command (a fixed angle)."""

    NO_SETTLE = FollowerConfig(enabled=True, turn_settle_s=0)

    def test_a_spinning_car_leaves_turn_one_coast_before_the_bearing(self):
        path = follower([(1.0, 0.0)], self.NO_SETTLE)
        commands = spin(path, -60.0, 100.0, 8)          # heading -60 -> +10 deg, error 60 -> -10
        errors = [math.degrees(c.heading_error_rad) for c in commands]
        first_drive = next(i for i, c in enumerate(commands) if c.mode == DRIVE)
        self.assertGreater(errors[first_drive], 10.0)    # left TURN while still > 10 deg away
        self.assertLessEqual(errors[first_drive], self.NO_SETTLE.turn_coast_deg)

    def test_a_slow_spin_still_waits_for_the_exit_threshold(self):
        path = follower([(1.0, 0.0)], self.NO_SETTLE)
        commands = spin(path, -60.0, 5.0, 120)          # below turn_coast_rate_deg_s
        first_drive = next(c for c in commands if c.mode == DRIVE)
        self.assertLess(abs(math.degrees(first_drive.heading_error_rad)), 10.0)

    def test_no_early_exit_before_the_car_is_spinning(self):
        path = follower([(1.0, 0.0)], self.NO_SETTLE)
        self.assertEqual(path.step(0, 0, math.radians(-20), 0.1).mode, TURN)
        self.assertEqual(path.step(0, 0, math.radians(-20), 0.2).mode, TURN)   # standing still

    def test_turning_the_other_way_exits_early_too(self):
        path = follower([(1.0, 0.0)], self.NO_SETTLE)
        commands = spin(path, 60.0, -100.0, 8)           # clockwise, error -60 -> +10
        first_drive = next(c for c in commands if c.mode == DRIVE)
        self.assertGreater(abs(math.degrees(first_drive.heading_error_rad)), 10.0)

    def test_the_early_exit_can_be_switched_off(self):
        config = FollowerConfig(enabled=True, turn_settle_s=0, turn_coast_deg=0)
        commands = spin(follower([(1.0, 0.0)], config), -60.0, 100.0, 8)
        first_drive = next(c for c in commands if c.mode == DRIVE)
        self.assertLess(abs(math.degrees(first_drive.heading_error_rad)), 10.0)

    def test_a_single_pose_glitch_cannot_end_a_turn_far_from_the_target(self):
        path = follower([(1.0, 0.0)])
        path.step(0, 0, math.radians(-90), 0.1)
        glitch = path.step(0, 0, math.radians(-85), 0.2)
        self.assertEqual(glitch.mode, TURN)


class CoastLearningTest(unittest.TestCase):
    """Each turn measures how far the car coasted and corrects the exit angle of the next one."""

    CONFIG = FollowerConfig(enabled=True, turn_settle_s=0.4, turn_coast_deg=25.0)

    def one_turn(self, path, start_deg, coast_deg, t0=0.0):
        """Spin counter-clockwise at 100 deg/s toward a target at 0 deg, then coast `coast_deg`
        after the exit, then stand still until the car settles. Returns the time after it."""
        now, heading = t0, float(start_deg)
        while True:
            command = path.step(0.0, 0.0, math.radians(heading), now)
            if command.mode == SETTLE:
                break
            heading += 10.0
            now += 0.1
        exit_heading = heading
        final = exit_heading + coast_deg
        for i in range(1, 8):
            now += 0.1
            path.step(0.0, 0.0, math.radians(exit_heading + (final - exit_heading) * min(1, i / 3)), now)
            if i >= 5 and path.step(0.0, 0.0, math.radians(final), now + 0.05).mode != SETTLE:
                break
        return now + 0.2

    def learned(self, path, direction=1):
        return math.degrees(path._coast[direction])

    def test_a_bigger_coast_than_guessed_raises_the_exit_angle(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.one_turn(path, -90.0, 40.0)       # went 40 deg after leaving, the guess was 25
        self.assertGreater(self.learned(path), 25.0)

    def test_a_smaller_coast_lowers_it(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.one_turn(path, -90.0, 10.0)
        self.assertLess(self.learned(path), 25.0)

    def test_it_converges_to_a_steady_coast(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        t = 0.0
        for _ in range(6):
            t = self.one_turn(path, -90.0, 32.0, t)
            path.step(0.0, 0.0, 0.0, t)       # keep the follower in the same waypoint
            path._mode = TURN                 # next turn starts from TURN again
            path._rate = 0.0
        self.assertAlmostEqual(self.learned(path), 32.0 + 5.0, delta=6.0)

    def test_the_command_reports_the_learned_angle(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.assertAlmostEqual(path.step(0, 0, math.radians(-60), 0.1).coast_deg, 25.0)
        self.one_turn(path, -90.0, 40.0)
        self.assertGreater(path.step(0, 0, math.radians(-60), 9.0).coast_deg, 25.0)
        off = follower([(1.0, 0.0)], FollowerConfig(enabled=True, turn_coast_deg=0))
        self.assertIsNone(off.step(0, 0, math.radians(-60), 0.1).coast_deg)

    def test_directions_are_learned_separately(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.one_turn(path, -90.0, 40.0)
        self.assertAlmostEqual(self.learned(path, -1), 25.0)

    def test_the_estimate_stays_inside_its_limits(self):
        config = FollowerConfig(enabled=True, turn_coast_deg=25.0, turn_coast_max_deg=30.0)
        path = follower([(1.0, 0.0)], config)
        t = 0.0
        for _ in range(5):
            t = self.one_turn(path, -90.0, 80.0, t)
            path._mode = TURN
            path._rate = 0.0
        self.assertLessEqual(self.learned(path), 30.0 + 1e-6)

    def test_learning_can_be_switched_off(self):
        config = FollowerConfig(enabled=True, turn_coast_deg=25.0, turn_coast_gain=0.0)
        path = follower([(1.0, 0.0)], config)
        self.one_turn(path, -90.0, 40.0)
        self.assertAlmostEqual(self.learned(path), 25.0)

    def test_a_turn_ended_by_the_plain_threshold_teaches_nothing(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        commands = spin(path, -18.0, 5.0, 40)        # 5 deg/s: too slow for the early exit
        self.assertIn(SETTLE, [c.mode for c in commands])
        for now in (4.3, 4.4, 4.5, 4.6, 4.7, 4.8):
            path.step(0, 0, math.radians(30), now)   # then a wild pose
        self.assertAlmostEqual(self.learned(path), 25.0)


class SettleTest(unittest.TestCase):
    CONFIG = FollowerConfig(enabled=True, turn_coast_deg=0)      # settle on (0.4 s), no early exit

    def leave_turn(self, path):
        path.step(0, 0, math.radians(-60), 0.1)
        return path.step(0, 0, math.radians(-5), 0.2)          # error 5 deg < exit: leaves TURN

    def test_the_wheels_stop_after_a_turn(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        command = self.leave_turn(path)
        self.assertEqual((command.mode, command.left, command.right), (SETTLE, 0, 0))
        self.assertFalse(command.fault)

    def test_it_waits_at_least_the_settle_time(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.leave_turn(path)
        for now in (0.3, 0.4, 0.5):                            # heading still, but too early
            self.assertEqual(path.step(0, 0, math.radians(-5), now).mode, SETTLE)
        self.assertEqual(path.step(0, 0, math.radians(-5), 0.7).mode, DRIVE)

    def test_it_keeps_waiting_while_the_car_still_spins(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.leave_turn(path)
        heading = -5.0
        for i in range(1, 6):
            heading += 6.0                                      # 60 deg/s
            command = path.step(0, 0, math.radians(heading), 0.2 + 0.1 * i)
            self.assertEqual(command.mode, SETTLE, f"step {i}")

    def test_it_gives_up_waiting_after_the_maximum(self):
        path = follower([(1.0, 0.0)], self.CONFIG)
        self.leave_turn(path)
        heading, mode = -5.0, SETTLE
        for i in range(1, 15):
            heading += 6.0 if i % 2 else -6.0                   # camera noise, never still
            heading = max(-30.0, min(0.0, heading))
            mode = path.step(0, 0, math.radians(heading), 0.2 + 0.1 * i).mode
            if mode != SETTLE:
                break
        self.assertNotEqual(mode, SETTLE)
        self.assertLessEqual(0.2 + 0.1 * i, 0.2 + self.CONFIG.turn_settle_max_s + 0.15)

    def test_a_large_leftover_error_turns_again_and_a_small_one_drives(self):
        crooked = follower([(1.0, 0.0)], self.CONFIG)
        self.leave_turn(crooked)
        for now in (0.3, 0.4, 0.5, 0.6):                       # the car settles 30 deg short
            crooked.step(0, 0, math.radians(-30), now)
        self.assertEqual(crooked.step(0, 0, math.radians(-30), 0.7).mode, TURN)
        straight = follower([(1.0, 0.0)], self.CONFIG)
        self.leave_turn(straight)
        for now in (0.3, 0.4, 0.5, 0.6):
            straight.step(0, 0, math.radians(-3), now)
        self.assertEqual(straight.step(0, 0, math.radians(-3), 0.7).mode, DRIVE)

    def test_a_moderate_leftover_error_is_driven_out_not_turned_again(self):
        # 28/12 run 164223: the spin ended 14-27 deg off every time, and a 10 deg window made it
        # turn back and forth for 27 s without ever driving.
        for leftover in (-14, 21, -24):
            with self.subTest(leftover=leftover):
                path = follower([(1.0, 0.0)], self.CONFIG)
                self.leave_turn(path)
                for now in (0.3, 0.4, 0.5, 0.6):
                    path.step(0, 0, math.radians(leftover), now)
                command = path.step(0, 0, math.radians(leftover), 0.7)
                self.assertEqual(command.mode, DRIVE)

    def test_the_accept_window_is_set_by_the_config(self):
        tight = FollowerConfig(enabled=True, turn_coast_deg=0, turn_accept_deg=10.0)
        path = follower([(1.0, 0.0)], tight)
        self.leave_turn(path)
        for now in (0.3, 0.4, 0.5, 0.6):
            path.step(0, 0, math.radians(-14), now)
        self.assertEqual(path.step(0, 0, math.radians(-14), 0.7).mode, TURN)

    def test_the_accept_window_never_exceeds_the_enter_threshold(self):
        config = FollowerConfig(enabled=True, turn_coast_deg=0, turn_enter_deg=20.0,
                                turn_accept_deg=25.0)
        path = follower([(1.0, 0.0)], config)
        self.leave_turn(path)
        for now in (0.3, 0.4, 0.5, 0.6):
            path.step(0, 0, math.radians(-22), now)
        self.assertEqual(path.step(0, 0, math.radians(-22), 0.7).mode, TURN)

    def test_waiting_does_not_count_as_no_progress(self):
        config = FollowerConfig(enabled=True, turn_coast_deg=0, turn_settle_s=1.0,
                                turn_settle_max_s=2.0, progress_window_s=0.5)
        path = follower([(1.0, 0.0)], config)
        self.leave_turn(path)
        for i in range(1, 9):
            command = path.step(0, 0, math.radians(-5), 0.2 + 0.1 * i)
            self.assertIsNone(command.fault)

    def test_settle_can_be_switched_off(self):
        path = follower([(1.0, 0.0)], PLAIN)
        path.step(0, 0, math.radians(-60), 0.1)
        self.assertEqual(path.step(0, 0, math.radians(-5), 0.2).mode, DRIVE)

    def test_reaching_a_waypoint_while_settling_moves_on(self):
        path = follower([(1.0, 0.0), (1.0, 1.0)], self.CONFIG)
        self.leave_turn(path)
        command = path.step(0.97, 0.0, 0.0, 0.3)               # inside the 8 cm goal
        self.assertEqual(command.waypoint_index, 1)
        self.assertNotEqual(command.mode, SETTLE)


class ApproachTest(unittest.TestCase):
    """Reaching a waypoint: passing close counts, a swinging bearing is no fault, stop to turn."""

    def run_points(self, path, points, heading=0.0):
        commands = []
        for i, (x, y) in enumerate(points):
            commands.append(path.step(x, y, heading, 0.1 * (i + 1)))
        return commands

    PASS_BY = [(0.80, 0.09), (0.95, 0.09), (1.00, 0.09), (1.08, 0.09)]   # closest 0.09, then away

    def test_passing_close_by_counts_as_reached(self):
        path = follower([(1.0, 0.0), (1.0, 1.0)], FollowerConfig(enabled=True))
        commands = self.run_points(path, self.PASS_BY)
        self.assertEqual([c.waypoint_index for c in commands], [0, 0, 0, 1])

    def test_the_last_waypoint_needs_the_goal_tolerance(self):
        path = follower([(1.0, 0.0)], FollowerConfig(enabled=True))
        commands = self.run_points(path, self.PASS_BY)
        self.assertFalse(commands[-1].done)
        self.assertEqual(commands[-1].waypoint_index, 0)

    def test_capture_can_be_switched_off(self):
        config = FollowerConfig(enabled=True, capture_radius_m=0)
        path = follower([(1.0, 0.0), (1.0, 1.0)], config)
        commands = self.run_points(path, self.PASS_BY)
        self.assertEqual(commands[-1].waypoint_index, 0)

    def test_a_car_still_closing_in_is_not_taken_as_passed(self):
        path = follower([(1.0, 0.0), (1.0, 1.0)], FollowerConfig(enabled=True))
        commands = self.run_points(path, [(0.7, 0.09), (0.8, 0.09), (0.9, 0.09), (0.95, 0.09)])
        self.assertEqual(commands[-1].waypoint_index, 0)

    def test_moving_away_from_far_is_not_capture(self):
        path = follower([(1.0, 0.0), (1.0, 1.0)], FollowerConfig(enabled=True))
        commands = self.run_points(path, [(0.5, 0.3), (0.5, 0.3), (0.3, 0.3), (0.2, 0.3)])
        self.assertEqual(commands[-1].waypoint_index, 0)

    def test_a_swinging_bearing_near_the_target_is_not_a_wrong_way_turn(self):
        path = follower([(0.0, 0.1)])
        path.step(0.0, 0.0, 0.0, 0.1)                # error +90 degrees, 10 cm away
        command = path.step(0.0, 0.0, math.radians(-50), 0.2)
        self.assertIsNone(command.fault)
        far = FollowerConfig(enabled=True, wrong_way_min_distance_m=0.0)
        strict = follower([(0.0, 0.1)], far)
        strict.step(0.0, 0.0, 0.0, 0.1)
        self.assertEqual(strict.step(0.0, 0.0, math.radians(-50), 0.2).fault, "turning_wrong_way")

    def test_a_turn_after_a_waypoint_starts_from_a_stop(self):
        path = follower([(1.0, 0.0), (1.0, 1.0)])
        path.step(0.5, 0.0, 0.0, 0.1)                # driving along +x
        command = path.step(0.97, 0.0, 0.0, 0.2)     # reached: the next one is 90 deg to the left
        self.assertEqual((command.waypoint_index, command.mode, command.left, command.right),
                         (1, SETTLE, 0, 0))
        for now in (0.3, 0.4, 0.5):
            self.assertEqual(path.step(0.97, 0.0, 0.0, now).mode, SETTLE)
        self.assertEqual(path.step(0.97, 0.0, 0.0, 0.7).mode, TURN)

    def test_a_waypoint_straight_ahead_is_driven_on_without_stopping(self):
        path = follower([(1.0, 0.0), (2.0, 0.0)])
        path.step(0.5, 0.0, 0.0, 0.1)
        command = path.step(0.97, 0.0, 0.0, 0.2)
        self.assertEqual((command.waypoint_index, command.mode), (1, DRIVE))

    def test_a_mild_turn_to_the_next_waypoint_is_steered_not_stopped(self):
        path = follower([(1.0, 0.0), (2.0, 0.5)])    # 26 deg, just over the accept window
        path.step(0.5, 0.0, 0.0, 0.1)
        self.assertEqual(path.step(0.97, 0.0, math.radians(10), 0.2).mode, DRIVE)

    def test_the_first_waypoint_at_the_car_does_not_make_it_wait(self):
        path = follower([(0.0, 0.0), (0.0, 1.0)])
        command = path.step(0.0, 0.0, 0.0, 0.1)      # standing start, next one 90 deg left
        self.assertEqual((command.waypoint_index, command.mode), (1, TURN))

    def test_without_settle_the_old_switch_is_kept(self):
        config = FollowerConfig(enabled=True, turn_settle_s=0)
        path = follower([(1.0, 0.0), (1.0, 1.0)], config)
        path.step(0.5, 0.0, 0.0, 0.1)
        self.assertEqual(path.step(0.97, 0.0, 0.0, 0.2).mode, TURN)

    def test_bad_values_are_refused(self):
        for text in ({"capture_radius_m": 0.05}, {"capture_radius_m": -0.1},
                     {"wrong_way_min_distance_m": -1.0}):
            with self.subTest(text), self.assertRaises(ValueError):
                FollowerConfig(**text)


class OvershootModelTest(unittest.TestCase):
    """A rough car: PWM slews at the firmware's 2.0 up / 3.0 down per second, 104 deg/s at
    +-100 %. It reproduces the bench of 28/12 (the car keeps spinning after TURN ends)."""

    SPIN = math.radians(104)

    @staticmethod
    def slew(value, target, dt):
        rate = (2.0 if abs(target) > abs(value) else 3.0) * dt
        return value + max(-rate, min(rate, target - value))

    def drive(self, config, seconds=3.0):
        x = y = 0.0
        heading = math.radians(87.7)
        left = right = 0.0
        path = PathFollower([(-0.45, 0.57)], config, 0.0)
        modes, peak, now, error, driving_since = [], 0.0, 0.0, None, None
        while now < seconds:
            command = path.step(x, y, heading, now)
            if command.fault or command.done:
                break
            if command.mode == DRIVE and driving_since is None:
                driving_since = now
            if driving_since is not None and now >= driving_since + 1.0 and error is None:
                error = math.degrees(command.heading_error_rad)   # one second into the drive
            level = 1.0 if command.mode == TURN else 0.9
            sign = lambda v: math.copysign(1.0, v) if v else 0.0
            targets = sign(command.left) * level, sign(command.right) * level
            for _ in range(10):
                left = self.slew(left, targets[0], 0.01)
                right = self.slew(right, targets[1], 0.01)
                heading += self.SPIN * (right - left) / 2 * 0.01
                speed = 0.36 * (left + right) / 2
                x += speed * math.cos(heading) * 0.01
                y += speed * math.sin(heading) * 0.01
            modes.append(command.mode)
            peak = max(peak, math.degrees(heading))
            now += config.period_s
        return modes, peak, error

    def test_without_the_remedies_the_car_overshoots_far(self):
        config = FollowerConfig(enabled=True, turn_coast_deg=0, turn_settle_s=0, turn_enter_deg=180,
                                steer_max_percent=1)
        _, peak, error = self.drive(config, seconds=4.0)
        self.assertGreater(peak - 128.3, 30.0)       # past the bearing of 128 deg by 30+ deg
        self.assertLess(error, -40.0)

    def test_with_the_remedies_it_stops_near_the_bearing(self):
        config = FollowerConfig(enabled=True, turn_enter_deg=180, steer_max_percent=1)
        modes, peak, error = self.drive(config, seconds=4.0)
        self.assertIn(SETTLE, modes)
        self.assertLess(peak - 128.3, 20.0)          # the first guess of 25 deg is a bit long here
        self.assertLess(abs(error), config.turn_accept_deg)     # and the drive takes out the rest

    def test_a_coast_matching_the_car_stops_close_to_the_bearing(self):
        config = FollowerConfig(enabled=True, turn_enter_deg=180, steer_max_percent=1,
                                turn_coast_deg=15.0)           # this model coasts about 15 deg
        modes, peak, error = self.drive(config, seconds=4.0)
        self.assertLess(peak - 128.3, 8.0)
        self.assertLess(abs(error), 8.0)


class ConfigTest(unittest.TestCase):
    def test_the_new_settings_default_to_on(self):
        config = FollowerConfig()
        self.assertGreater(config.turn_coast_deg, 0)
        self.assertGreater(config.turn_settle_s, 0)

    def test_they_come_from_the_environment(self):
        config = load_follower_config({"PI_FOLLOWER_TURN_COAST_DEG": "0",
                                       "PI_FOLLOWER_TURN_SETTLE_S": "0.6",
                                       "PI_FOLLOWER_TURN_SETTLE_MAX_S": "1.5"})
        self.assertEqual((config.turn_coast_deg, config.turn_settle_s, config.turn_settle_max_s),
                         (0.0, 0.6, 1.5))

    def test_bad_values_are_refused(self):
        for text in ({"turn_settle_s": -0.1}, {"turn_coast_gain": 1.5},
                     {"turn_settle_s": 1.5, "turn_settle_max_s": 1.0},
                     {"settle_rate_deg_s": 0.0}, {"turn_coast_max_deg": 120.0}, {"turn_coast_deg": 50.0},
                     {"turn_accept_deg": 5.0}, {"turn_accept_deg": 0.0}):
            with self.subTest(text), self.assertRaises(ValueError):
                FollowerConfig(**text)


if __name__ == "__main__":
    unittest.main()
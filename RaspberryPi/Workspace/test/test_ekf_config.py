"""EKF noise and limits: defaults, PI_EKF_* overrides, and refusal of bad values."""

import unittest

from robot_pi.ekf.ekf_config import EkfConfig, load_ekf_config


class LoadConfigTest(unittest.TestCase):
    def test_defaults_when_nothing_is_set(self):
        self.assertEqual(load_ekf_config({}), EkfConfig())

    def test_the_measured_idle_gyro_noise_is_the_default(self):
        self.assertEqual(EkfConfig().gyro_noise_rad_s, 0.002)
        self.assertEqual(EkfConfig().gyro_sign, 1.0)

    def test_the_pose_delay_defaults_to_the_measured_150_ms_and_zero_turns_it_off(self):
        self.assertEqual(EkfConfig().pose_delay_ms, 150)
        self.assertEqual(load_ekf_config({"PI_EKF_POSE_DELAY_MS": "0"}).pose_delay_ms, 0)
        self.assertEqual(load_ekf_config({"PI_EKF_POSE_DELAY_MS": " 1000 "}).pose_delay_ms, 1000)

    def test_the_wheel_sign_defaults_to_negative_until_the_encoders_read_forward_positive(self):
        self.assertEqual(EkfConfig().wheel_sign, -1.0)
        self.assertEqual(load_ekf_config({"PI_EKF_WHEEL_SIGN": "1"}).wheel_sign, 1.0)

    def test_variables_override_the_defaults(self):
        config = load_ekf_config({"PI_EKF_GYRO_SIGN": "-1", "PI_EKF_POSE_XY_NOISE_M": "0.05",
                                  "PI_EKF_GATE_RESET_COUNT": "7", "PI_EKF_POSE_MAX_AGE_MS": " 800 "})
        self.assertEqual((config.gyro_sign, config.pose_xy_noise_m,
                          config.gate_reset_count, config.pose_max_age_ms),
                         (-1.0, 0.05, 7, 800))

    def test_bad_values_raise_with_the_variable_name(self):
        cases = {
            "PI_EKF_GYRO_SIGN": ["0", "2", "x", ""],
            "PI_EKF_WHEEL_SIGN": ["0", "2", "x", ""],
            "PI_EKF_POSE_XY_NOISE_M": ["0", "-0.1", "abc", "nan", "inf", ""],
            "PI_EKF_GATE_RESET_COUNT": ["0", "-1", "2.5", "abc", ""],
            "PI_EKF_POSE_MAX_AGE_MS": ["0", "1.5", "-5"],
            "PI_EKF_POSE_DELAY_MS": ["1001", "-1", "1.5", "abc", ""],
        }
        for name, values in cases.items():
            for value in values:
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError) as caught:
                        load_ekf_config({name: value})
                    self.assertIn(name, str(caught.exception))


class MainEnvTest(unittest.TestCase):
    def test_every_ekf_variable_may_be_set_from_main_env(self):
        from robot_pi.app.main_config import CONFIG_KEYS
        from robot_pi.ekf.ekf_config import ekf_environment_names
        names = ekf_environment_names()
        self.assertIn("PI_EKF_GYRO_SIGN", names)
        self.assertIn("PI_EKF_POSE_MAX_AGE_MS", names)
        self.assertLessEqual(names, CONFIG_KEYS)


if __name__ == "__main__":
    unittest.main()

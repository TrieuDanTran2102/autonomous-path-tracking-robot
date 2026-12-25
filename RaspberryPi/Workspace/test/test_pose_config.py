"""Pose time limits: defaults, environment loading, and a refused bad start."""

import os
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import main as pi_main
from robot_pi.app.main_config import CONFIG_KEYS, load_main_environment
from robot_pi.app.shutdown import ShutdownReport
from robot_pi.pose.pose_config import PoseThresholds, load_pose_thresholds

REPO_ROOT = Path(__file__).resolve().parents[3]
WORKSPACE = Path(__file__).resolve().parents[1]


class PoseThresholdTest(unittest.TestCase):
    def test_defaults_are_the_values_recorded_in_safety_yaml(self):
        thresholds = load_pose_thresholds({})
        self.assertEqual(thresholds, PoseThresholds(300, 2000))
        text = (REPO_ROOT / "config" / "safety.yaml").read_text(encoding="utf-8")
        recorded = {key: int(value) for key, value in
                    re.findall(r"^(pose_timeout_ms|pose_session_expiry_ms):\s*(\d+)", text,
                               re.MULTILINE)}
        self.assertEqual(recorded, {"pose_timeout_ms": thresholds.pose_timeout_ms,
                                    "pose_session_expiry_ms": thresholds.session_expiry_ms})

    def test_environment_overrides_each_limit(self):
        thresholds = load_pose_thresholds({"PI_POSE_TIMEOUT_MS": "450",
                                           "PI_POSE_SESSION_EXPIRY_MS": " 3000 "})
        self.assertEqual(thresholds, PoseThresholds(450, 3000))

    def test_values_that_are_not_positive_integers_are_refused_with_the_variable_name(self):
        for name in ("PI_POSE_TIMEOUT_MS", "PI_POSE_SESSION_EXPIRY_MS"):
            for bad in ("abc", "", "  ", "0", "-5", "1.5", "1e3", "300ms"):
                with self.subTest(name=name, value=bad):
                    with self.assertRaisesRegex(ValueError, name):
                        load_pose_thresholds({name: bad})

    def test_the_limits_can_be_set_from_the_private_main_env_file(self):
        self.assertLessEqual({"PI_POSE_TIMEOUT_MS", "PI_POSE_SESSION_EXPIRY_MS"}, CONFIG_KEYS)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_POSE_TIMEOUT_MS=500\nPI_POSE_SESSION_EXPIRY_MS=4000\n",
                            encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_main_environment(path)
                self.assertEqual(load_pose_thresholds(os.environ), PoseThresholds(500, 4000))

    def test_the_example_env_file_documents_both_limits(self):
        text = (WORKSPACE / "config" / "main.env.example").read_text(encoding="utf-8")
        self.assertIn("PI_POSE_TIMEOUT_MS", text)
        self.assertIn("PI_POSE_SESSION_EXPIRY_MS", text)


class BadLimitRefusesStartTest(unittest.TestCase):
    def test_pi_exits_with_the_reason_instead_of_running_with_a_bad_limit(self):
        report = ShutdownReport()
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(pi_main, "TOKEN", "test-token"), \
             patch.dict(os.environ, {"PI_POSE_TIMEOUT_MS": "abc"}):
            with self.assertRaises(SystemExit) as caught:
                pi_main.main(threading.Event(), report=report,
                             shutdown_log=Path(directory) / "pi_uart_shutdown.log")
        self.assertIn("PI_POSE_TIMEOUT_MS", str(caught.exception))


if __name__ == "__main__":
    unittest.main()

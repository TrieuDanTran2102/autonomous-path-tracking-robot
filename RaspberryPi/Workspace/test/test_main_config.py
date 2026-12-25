"""Private startup configuration checks; no UART is opened."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from robot_pi.app.main_config import load_main_environment


class MainConfigTest(unittest.TestCase):
    def test_file_populates_unset_settings(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("# Pi settings\nPI_API_TOKEN=from-file\n"
                            "PI_ARUCO_DATA_DIR=/data/aruco\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_main_environment(path)
                self.assertEqual(os.environ["PI_API_TOKEN"], "from-file")
                self.assertEqual(os.environ["PI_ARUCO_DATA_DIR"], "/data/aruco")

    def test_environment_overrides_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=from-file\nPI_ARUCO_DATA_DIR=0\n", encoding="utf-8")
            with patch.dict(os.environ, {"PI_API_TOKEN": "from-shell",
                                              "PI_ARUCO_DATA_DIR": "1"}, clear=True):
                load_main_environment(path)
                self.assertEqual(os.environ["PI_API_TOKEN"], "from-shell")
                self.assertEqual(os.environ["PI_ARUCO_DATA_DIR"], "1")

    def test_removed_camera_keys_in_an_old_file_are_ignored_not_fatal(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=from-file\nPI_CAMERA_DEVICE=/dev/video0\n"
                            "PI_CAMERA_ENABLED=1\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_main_environment(path)
                self.assertEqual(os.environ["PI_API_TOKEN"], "from-file")
                self.assertNotIn("PI_CAMERA_DEVICE", os.environ)
                self.assertNotIn("PI_CAMERA_ENABLED", os.environ)

    def test_unknown_keys_are_still_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=from-file\nPI_TYPO=1\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(ValueError, "Invalid configuration key"):
                    load_main_environment(path)

    def test_missing_file_preserves_existing_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"PI_API_TOKEN": "existing"}, clear=True):
                load_main_environment(Path(directory) / "missing.env")
                self.assertEqual(os.environ["PI_API_TOKEN"], "existing")
                self.assertNotIn("PI_ARUCO_DATA_DIR", os.environ)

    def test_invalid_file_does_not_apply_partial_settings_or_echo_secret(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=private-value\nPI_ARUCO_DATA_DIR=\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(ValueError, "Empty configuration value") as error:
                    load_main_environment(path)
                self.assertNotIn("PI_API_TOKEN", os.environ)
                self.assertNotIn("private-value", str(error.exception))

    def test_main_reads_config_before_http_server_import(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / ".config" / "robot-pi" / "main.env"
            config.parent.mkdir(parents=True)
            config.write_text("PI_API_TOKEN=integration-token\nPI_ARUCO_DATA_DIR=1\n",
                              encoding="utf-8")
            script = ("from pathlib import Path; import sys, os; "
                      "Path.home = lambda: Path(sys.argv[1]); "
                      "import main; "
                      "assert main.TOKEN == 'integration-token'; "
                      "assert os.environ['PI_ARUCO_DATA_DIR'] == '1'")
            env = os.environ.copy()
            env.pop("PI_API_TOKEN", None)
            env.pop("PI_ARUCO_DATA_DIR", None)
            workspace = str(Path(__file__).resolve().parents[1])
            env["PYTHONPATH"] = workspace
            result = subprocess.run([sys.executable, "-c", script, directory], env=env,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

"""Private startup configuration checks; no UART or camera is opened."""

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
                            "PI_CAMERA_DEVICE=/dev/v4l/by-id/camera\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                load_main_environment(path)
                self.assertEqual(os.environ["PI_API_TOKEN"], "from-file")
                self.assertEqual(os.environ["PI_CAMERA_DEVICE"], "/dev/v4l/by-id/camera")

    def test_environment_overrides_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=from-file\nPI_CAMERA_DEVICE=0\n", encoding="utf-8")
            with patch.dict(os.environ, {"PI_API_TOKEN": "from-shell",
                                              "PI_CAMERA_DEVICE": "1"}, clear=True):
                load_main_environment(path)
                self.assertEqual(os.environ["PI_API_TOKEN"], "from-shell")
                self.assertEqual(os.environ["PI_CAMERA_DEVICE"], "1")

    def test_missing_file_preserves_existing_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.dict(os.environ, {"PI_API_TOKEN": "existing"}, clear=True):
                load_main_environment(Path(directory) / "missing.env")
                self.assertEqual(os.environ["PI_API_TOKEN"], "existing")
                self.assertNotIn("PI_CAMERA_DEVICE", os.environ)

    def test_invalid_file_does_not_apply_partial_settings_or_echo_secret(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "main.env"
            path.write_text("PI_API_TOKEN=private-value\nPI_CAMERA_DEVICE=\n", encoding="utf-8")
            with patch.dict(os.environ, {}, clear=True):
                with self.assertRaisesRegex(ValueError, "Empty configuration value") as error:
                    load_main_environment(path)
                self.assertNotIn("PI_API_TOKEN", os.environ)
                self.assertNotIn("private-value", str(error.exception))

    def test_main_reads_config_before_http_server_import(self):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / ".config" / "robot-pi" / "main.env"
            config.parent.mkdir(parents=True)
            config.write_text("PI_API_TOKEN=integration-token\nPI_CAMERA_DEVICE=1\n",
                              encoding="utf-8")
            script = ("from pathlib import Path; import sys, os; "
                      "Path.home = lambda: Path(sys.argv[1]); "
                      "import main; "
                      "assert main.TOKEN == 'integration-token'; "
                      "assert os.environ['PI_CAMERA_DEVICE'] == '1'")
            env = os.environ.copy()
            env.pop("PI_API_TOKEN", None)
            env.pop("PI_CAMERA_DEVICE", None)
            workspace = str(Path(__file__).resolve().parents[1])
            env["PYTHONPATH"] = workspace
            result = subprocess.run([sys.executable, "-c", script, directory], env=env,
                                    capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()

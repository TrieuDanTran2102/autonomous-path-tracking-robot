"""watch_ekf reports each route in words, against a real PiHttpServer (no hardware)."""

import contextlib
import io
import os
import threading
import unittest
from unittest import mock

from robot_pi.api.http_server import PiHttpServer
from robot_pi.diagnostics import watch_ekf
from robot_pi.pose.pose_intake import PoseIntake

TOKEN = "secret"
SAMPLE = {"schema_version": 1, "camera_session_id": "cam-1", "seq": 1,
          "capture_time_ms": 1, "status": "VALID", "quality": 0.9,
          "pose": {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5}}
ESTIMATE = {"x_m": 1.0, "y_m": 2.0, "heading_rad": 0.5, "v_mps": 0.2, "usable": True,
            "age_ms": 3, "camera_age_ms": 40,
            "sources": {"gyro": True, "wheel": False, "camera": True}}


class WatchEkfTest(unittest.TestCase):
    def serve(self, **hooks):
        server = PiHttpServer(("127.0.0.1", 0), TOKEN, **hooks)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        return server.server_address[1]

    def test_every_route_with_data_is_shown(self):
        intake = PoseIntake()
        intake.submit(SAMPLE)
        port = self.serve(
            pose_intake=intake, read_pose_estimate=lambda: ESTIMATE,
            read_imu_telemetry=lambda: {"sample_id": 5, "age_ms": 4, "state": 2,
                                        "yaw_rate_rad_s": 0.31},
            read_motor_telemetry=lambda: {"sample_id": 9, "age_ms": 50, "wheel_speed_mps": {
                "FL": None, "FR": None, "RL": 0.21, "RR": 0.19}})
        camera, gz, wheels, estimate = watch_ekf.render_round("127.0.0.1", port, TOKEN)
        self.assertIn("heading=0.500", camera)
        self.assertIn("yaw_rate=+0.310 rad/s state=2", gz)
        self.assertIn("RL=+0.210 RR=+0.190", wheels)
        self.assertIn("x=1.000 y=2.000 heading=0.500", estimate)
        self.assertIn("usable=True", estimate)
        self.assertIn("gyro=True wheel=False camera=True", estimate)

    def test_204_is_reported_as_no_sample_not_as_an_error(self):
        port = self.serve(pose_intake=PoseIntake())
        _camera, gz, wheels, estimate = watch_ekf.render_round("127.0.0.1", port, TOKEN)
        for line in (gz, wheels, estimate):
            self.assertIn("204 (no sample yet)", line)

    def test_a_wrong_token_is_named_instead_of_a_traceback(self):
        port = self.serve(pose_intake=PoseIntake())
        for line in watch_ekf.render_round("127.0.0.1", port, "wrong"):
            self.assertIn("401 unauthorized", line)
            self.assertIn("PI_API_TOKEN", line)

    def test_an_unreachable_pi_is_not_confused_with_204(self):
        # Port 1 is never listening; connection is refused at once.
        for line in watch_ekf.render_round("127.0.0.1", 1, TOKEN):
            self.assertIn("cannot reach 127.0.0.1:1", line)
            self.assertNotIn("204", line)

    def test_an_old_pi_without_the_estimate_route_is_told_so(self):
        from http.server import BaseHTTPRequestHandler, HTTPServer

        class Old(BaseHTTPRequestHandler):
            def do_GET(self):
                body = b'{"error":"not_found"}'
                self.send_response(404)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass
        server = HTTPServer(("127.0.0.1", 0), Old)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join()))
        lines = watch_ekf.render_round("127.0.0.1", server.server_address[1], TOKEN)
        self.assertTrue(all("404 not found" in line for line in lines))

    def test_an_answer_with_unexpected_fields_is_shown_not_raised(self):
        port = self.serve(pose_intake=PoseIntake(), read_pose_estimate=lambda: {"hello": 1})
        estimate = watch_ekf.render_round("127.0.0.1", port, TOKEN)[3]
        self.assertIn("unexpected answer", estimate)

    def test_main_needs_a_token_and_prints_one_round_with_once(self):
        with mock.patch.dict(os.environ, {"PI_API_TOKEN": ""}), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(watch_ekf.main(["--once"]), 2)
        self.assertIn("PI_API_TOKEN", err.getvalue())
        port = self.serve(pose_intake=PoseIntake(), read_pose_estimate=lambda: ESTIMATE)
        with mock.patch.dict(os.environ, {"PI_API_TOKEN": TOKEN}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(watch_ekf.main(["--once", "--host", "127.0.0.1",
                                             "--port", str(port)]), 0)
        self.assertEqual(out.getvalue().count("estimate:"), 1)


if __name__ == "__main__":
    unittest.main()

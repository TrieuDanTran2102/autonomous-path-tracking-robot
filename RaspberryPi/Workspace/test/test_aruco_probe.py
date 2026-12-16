"""Stage 0 terminal behavior with generated camera frames and no hardware."""

import io
import time
import unittest

import cv2
import numpy as np

from robot_pi.camera.camera_service import CameraFrame
from robot_pi.diagnostics.aruco_probe import run_probe


class OneFrameFeed:
    def __init__(self, image):
        self.frame = CameraFrame(1, time.monotonic(), 0, image, b"unused")
        self.started = False
        self.stopped = False

    def start(self):
        self.started = True

    def latest(self):
        return self.frame

    def failure(self):
        return None

    def stop(self):
        self.stopped = True


class ArucoProbeTest(unittest.TestCase):
    def test_known_marker_id_is_printed_to_terminal(self):
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        marker = cv2.aruco.generateImageMarker(dictionary, 17, 160)
        image = np.full((300, 300, 3), 255, dtype=np.uint8)
        image[70:230, 70:230] = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
        feed = OneFrameFeed(image)
        output, error = io.StringIO(), io.StringIO()

        result = run_probe(feed, seconds=1, max_frames=1, output=output, error=error)

        self.assertEqual(result, 0)
        self.assertIn("MARKER_ID=17", output.getvalue())
        self.assertEqual(error.getvalue(), "")
        self.assertTrue(feed.started)
        self.assertTrue(feed.stopped)

    def test_blank_frame_reports_no_marker(self):
        feed = OneFrameFeed(np.full((300, 300, 3), 255, dtype=np.uint8))
        output, error = io.StringIO(), io.StringIO()

        result = run_probe(feed, seconds=1, max_frames=1, output=output, error=error)

        self.assertEqual(result, 0)
        self.assertEqual(output.getvalue(), "NO_MARKER\n")
        self.assertEqual(error.getvalue(), "")
        self.assertTrue(feed.stopped)

    def test_camera_failure_is_separate_and_releases_feed(self):
        feed = OneFrameFeed(np.full((300, 300, 3), 255, dtype=np.uint8))
        feed.failure = lambda: "Cannot open camera 0"
        output, error = io.StringIO(), io.StringIO()

        result = run_probe(feed, seconds=1, output=output, error=error)

        self.assertEqual(result, 2)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("CAMERA_ERROR: Cannot open camera 0", error.getvalue())
        self.assertTrue(feed.stopped)


if __name__ == "__main__":
    unittest.main()

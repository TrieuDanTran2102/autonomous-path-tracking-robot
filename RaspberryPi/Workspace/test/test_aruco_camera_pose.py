"""Marker-map contract and camera-pose replay through public Pi interfaces."""

import json
import http.client
import queue
import tempfile
import threading
import time
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from robot_pi.diagnostics.replay_aruco_pose import main as replay_main
from robot_pi.api.http_server import PiHttpServer
from robot_pi.camera.camera_service import CameraConfig, CameraFeed
from robot_pi.vision.aruco_observations import ArucoObservationFeed
from robot_pi.vision.aruco_pose_log import ArucoPoseRecorder
from robot_pi.vision.marker_map import MarkerMapError, marker_map_from_payload


MODE = {"device": "camera-0", "width_px": None, "height_px": None,
        "fps": None, "frame_width_px": 640, "frame_height_px": 480}


def marker_map_payload():
    return {"schema_version": 1, "map_version": "test-floor-1",
            "dictionary": "DICT_4X4_50",
            "coordinate_frame": {
                "origin": "bottom_left", "x_axis": "right", "y_axis": "up",
                "z_axis": "up", "length_unit": "m", "angle_unit": "rad",
                "heading_reference": "marker_top_left_to_top_right"},
            "markers": [{"id": 7, "side_length_m": 0.1,
                         "center": {"x_m": 1.0, "y_m": 2.0},
                         "heading_rad": 0.0}]}


class MarkerMapContractTest(unittest.TestCase):
    def test_same_payload_can_be_loaded_from_memory_and_rejects_duplicate_or_invalid_ids(self):
        catalog = marker_map_from_payload(marker_map_payload())
        self.assertEqual(catalog.markers[7].side_length_m, 0.1)
        invalid = marker_map_payload()
        invalid["markers"].append(dict(invalid["markers"][0]))
        with self.assertRaises(MarkerMapError):
            marker_map_from_payload(invalid)
        invalid["markers"][1]["id"] = 50
        with self.assertRaises(MarkerMapError):
            marker_map_from_payload(invalid)
        invalid["markers"][1]["id"] = 17
        invalid["markers"][1]["side_length_m"] = 0
        with self.assertRaises(MarkerMapError):
            marker_map_from_payload(invalid)


class ReplayPoseTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.session_id = str(uuid.uuid4())
        self.calibration_id = str(uuid.uuid4())
        self.intrinsics = self.root / "intrinsics.json"
        self.marker_map = self.root / "marker_map.json"
        self.marker_map.write_text(json.dumps(marker_map_payload()), encoding="utf-8")
        self.intrinsics.write_text(json.dumps({
            "schema_version": 1, "calibration_version": self.calibration_id,
            "camera_mode": MODE, "camera_matrix": [[700, 0, 320], [0, 700, 240], [0, 0, 1]],
            "distortion_coefficients": [0, 0, 0, 0, 0]}), encoding="utf-8")
        folder = self.root / "sessions" / self.session_id
        folder.mkdir(parents=True)
        (folder / "session.json").write_text(json.dumps({
            "schema_version": 1, "session_id": self.session_id,
            "camera_session_id": "test-camera", "camera_mode": MODE,
            "created_time_ms": 1000}), encoding="utf-8")
        self.next_frame_id = 0

    @staticmethod
    def marker_image(marker_id=7, target=None):
        image = np.full((480, 640, 3), 255, np.uint8)
        marker = cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), marker_id, 180)
        source = np.float32([[0, 0], [179, 0], [179, 179], [0, 179]])
        if target is None:
            target = np.float32([[230, 155], [405, 170], [390, 340], [210, 325]])
        transform = cv2.getPerspectiveTransform(source, target)
        warped = cv2.warpPerspective(marker, transform, (640, 480), borderValue=255)
        image[:] = cv2.cvtColor(warped, cv2.COLOR_GRAY2BGR)
        return image

    @staticmethod
    def projected_marker_image():
        side = 0.1
        corners_3d = np.float64([[-side / 2, side / 2, 0],
                                 [side / 2, side / 2, 0],
                                 [side / 2, -side / 2, 0],
                                 [-side / 2, -side / 2, 0]])
        rvec = np.float64([2.75, 0.18, 0.08])
        tvec = np.float64([0.02, -0.015, 0.5])
        camera_matrix = np.float64([[700, 0, 320], [0, 700, 240], [0, 0, 1]])
        projected, _ = cv2.projectPoints(corners_3d, rvec, tvec,
                                         camera_matrix, np.zeros(5))
        marker = cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 7, 240)
        transform = cv2.getPerspectiveTransform(
            np.float32([[0, 0], [239, 0], [239, 239], [0, 239]]),
            projected.reshape(4, 2).astype(np.float32))
        image = cv2.warpPerspective(marker, transform, (640, 480), borderValue=255)
        marker_to_camera, _ = cv2.Rodrigues(rvec)
        expected_position = np.float64([1, 2, 0]) - marker_to_camera.T @ tvec
        expected_rotation = marker_to_camera.T
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR), expected_position, expected_rotation

    def save(self, image, *, selected=True, ground_truth=None):
        self.next_frame_id += 1
        capture_id = str(uuid.uuid4())
        folder = self.root / "sessions" / self.session_id / "pose_test"
        folder.mkdir(parents=True, exist_ok=True)
        self.assertTrue(cv2.imwrite(str(folder / f"{capture_id}.png"), image))
        metadata = {"schema_version": 1, "session_id": self.session_id,
                    "capture_id": capture_id, "mode": "pose_test",
                    "camera_session_id": "test-camera", "frame_id": self.next_frame_id,
                    "capture_time_ms": 1000 + self.next_frame_id,
                    "frame_width_px": 640, "frame_height_px": 480,
                    "file_name": f"{capture_id}.png", "selected": selected}
        if ground_truth is not None:
            metadata["ground_truth_camera_pose"] = ground_truth
        (folder / f"{capture_id}.json").write_text(json.dumps(metadata), encoding="utf-8")
        return capture_id

    def replay(self):
        code = replay_main(["--data-root", str(self.root), "--session-id", self.session_id,
                            "--intrinsics", str(self.intrinsics),
                            "--marker-map", str(self.marker_map)])
        runs = list((self.root / "pose_runs").glob("*/results.jsonl"))
        self.assertEqual(len(runs), 1)
        records = [json.loads(line) for line in runs[0].read_text(encoding="utf-8").splitlines()]
        return code, {record["capture_id"]: record for record in records}

    def test_replay_writes_camera_pose_and_explicit_null_reasons(self):
        good = self.save(self.marker_image())
        unknown = self.save(self.marker_image(17))
        absent = self.save(np.full((480, 640, 3), 255, np.uint8))
        skipped = self.save(self.marker_image(), selected=False)

        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertEqual(records[good]["status"], "POSE_OK")
        self.assertIsNotNone(records[good]["pose"])
        self.assertEqual(records[good]["marker_ids_used"], [7])
        self.assertEqual(records[good]["map_version"], "test-floor-1")
        self.assertEqual(records[good]["intrinsics_version"], self.calibration_id)
        self.assertGreater(records[good]["pose"]["position_m"]["z_m"], 0)
        self.assertIsNone(records[good]["ground_truth_error"])
        self.assertEqual((records[unknown]["pose"], records[unknown]["reason"]),
                         (None, "UNKNOWN_MARKER"))
        self.assertEqual((records[absent]["pose"], records[absent]["reason"]),
                         (None, "NO_MARKER"))
        self.assertEqual((records[skipped]["pose"], records[skipped]["reason"]),
                         (None, "NOT_SELECTED"))

    def test_known_projected_marker_recovers_camera_position_and_orientation(self):
        image, expected_position, expected_rotation = self.projected_marker_image()
        capture_id = self.save(image)
        code, records = self.replay()
        self.assertEqual(code, 0)
        result = records[capture_id]
        self.assertEqual(result["status"], "POSE_OK", result)
        position = result["pose"]["position_m"]
        actual_position = np.float64([position[key] for key in ("x_m", "y_m", "z_m")])
        actual_rotation = np.asarray(result["pose"]["rotation_map_camera"])
        self.assertLess(np.linalg.norm(actual_position - expected_position), 0.04)
        self.assertLess(np.linalg.norm(actual_rotation - expected_rotation), 0.15)

    def test_wrong_intrinsics_mode_does_not_reuse_a_pose(self):
        capture_id = self.save(self.marker_image())
        artifact = json.loads(self.intrinsics.read_text(encoding="utf-8"))
        artifact["camera_mode"]["frame_width_px"] = 320
        self.intrinsics.write_text(json.dumps(artifact), encoding="utf-8")

        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertIsNone(records[capture_id]["pose"], records[capture_id]["candidates"])
        self.assertEqual(records[capture_id]["reason"], "INTRINSICS_MISMATCH")

    def test_missing_intrinsics_and_map_have_distinct_reasons(self):
        capture_id = self.save(self.marker_image())
        self.intrinsics.unlink()
        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertEqual(records[capture_id]["reason"], "INTRINSICS_MISSING")

    def test_missing_marker_map_has_distinct_reason(self):
        capture_id = self.save(self.marker_image())
        self.marker_map.unlink()
        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertEqual(records[capture_id]["reason"], "MARKER_MAP_MISSING")

    def test_only_complete_independent_pose_contributes_to_error(self):
        without_survey = self.save(self.marker_image())
        with_survey = self.save(self.marker_image(), ground_truth={
            "position_m": {"x_m": 1.0, "y_m": 2.0, "z_m": 0.4},
            "rotation_map_camera": [[1, 0, 0], [0, -1, 0], [0, 0, -1]]})
        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertIsNone(records[without_survey]["ground_truth_error"])
        self.assertIsNotNone(records[with_survey]["ground_truth_error"])
        self.assertGreaterEqual(records[with_survey]["ground_truth_error"]["position_m"], 0)

    def test_invalid_marker_map_yields_reason_without_inventing_pose(self):
        capture_id = self.save(self.marker_image())
        catalog = marker_map_payload()
        catalog["markers"][0]["side_length_m"] = -1
        self.marker_map.write_text(json.dumps(catalog), encoding="utf-8")
        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertIsNone(records[capture_id]["pose"])
        self.assertEqual(records[capture_id]["reason"], "MARKER_MAP_INVALID")

    def test_occluded_marker_does_not_reuse_pose_from_an_earlier_frame(self):
        good = self.save(self.marker_image())
        image = self.marker_image()
        image[145:350, 210:400] = 255
        occluded = self.save(image)
        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertIsNotNone(records[good]["pose"])
        self.assertIsNone(records[occluded]["pose"])
        self.assertEqual(records[occluded]["reason"], "NO_MARKER")

    def test_two_prints_with_the_same_registered_id_are_ambiguous(self):
        image = np.full((480, 640, 3), 255, np.uint8)
        marker = cv2.aruco.generateImageMarker(
            cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50), 7, 120)
        color = cv2.cvtColor(marker, cv2.COLOR_GRAY2BGR)
        image[100:220, 80:200] = color
        image[260:380, 400:520] = color
        capture_id = self.save(image)
        code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertIsNone(records[capture_id]["pose"])
        self.assertEqual(records[capture_id]["reason"], "DUPLICATE_MARKER_IN_FRAME")

    def test_nearly_equal_planar_pnp_solutions_are_rejected(self):
        image = self.marker_image(target=np.float32([
            [230, 155], [405, 170], [390, 339], [210, 325]]))
        capture_id = self.save(image)
        code, records = self.replay()
        self.assertEqual(code, 0)
        result = records[capture_id]
        self.assertEqual(result["reason"], "PNP_AMBIGUOUS", result["candidates"])
        self.assertIsNone(result["pose"])
        self.assertEqual(len(result["candidates"]), 2)

    def test_pnp_solver_with_no_solution_returns_null_for_that_frame(self):
        capture_id = self.save(self.marker_image())
        # OpenCV's documented zero-solution result at the library boundary.
        with patch("robot_pi.vision.camera_pose.cv2.solvePnPGeneric",
                   return_value=(0, (), (), None)):
            code, records = self.replay()
        self.assertEqual(code, 0)
        self.assertIsNone(records[capture_id]["pose"])
        self.assertEqual(records[capture_id]["reason"], "PNP_FAILED")
        self.assertEqual(records[capture_id]["marker_ids_observed"], [7])

    def test_live_pnp_failure_does_not_hide_stage_zero_marker_over_http(self):
        class FakeCapture:
            def __init__(self):
                self.frames = queue.Queue()

            def read(self):
                return True, self.frames.get(timeout=3)

            def release(self):
                pass

        capture = FakeCapture()
        camera_config = CameraConfig(device="camera-0", preview_fps=1000)
        feed = CameraFeed(camera_config, opener=lambda _config: capture,
                          encoder=lambda _image, _quality: b"jpeg")
        recorder = ArucoPoseRecorder(
            root=self.root, camera_config=camera_config, session_id="test-camera",
            intrinsics_path=self.root / "missing-intrinsics.json",
            marker_map_path=self.marker_map)
        observations = ArucoObservationFeed(feed, session_id="test-camera",
                                             pose_recorder=recorder)
        with PiHttpServer(("127.0.0.1", 0), "secret") as server:
            server.read_aruco_observations = observations.latest
            thread = threading.Thread(target=server.serve_forever,
                                      kwargs={"poll_interval": 0.01})
            thread.start()
            feed.start()
            observations.start()
            try:
                capture.frames.put(self.marker_image())
                deadline = time.monotonic() + 2
                payload = None
                while time.monotonic() < deadline:
                    connection = http.client.HTTPConnection("127.0.0.1", server.server_port)
                    connection.request("GET", "/v1/camera/aruco",
                                       headers={"Authorization": "Bearer secret"})
                    response = connection.getresponse()
                    payload = json.loads(response.read())
                    connection.close()
                    if payload["status"] == "DETECTED" and recorder.output.is_file():
                        break
                    time.sleep(0.01)
                self.assertEqual(payload["status"], "DETECTED")
                self.assertEqual([item["id"] for item in payload["observations"]], [7])
                logged = json.loads(recorder.output.read_text(encoding="utf-8").splitlines()[0])
                self.assertIsNone(logged["pose"])
                self.assertEqual(logged["reason"], "INTRINSICS_MISSING")
                self.assertEqual(logged["frame_id"], payload["frame_id"])
                deadline = time.monotonic() + 2
                latest = None
                while time.monotonic() < deadline:
                    lines = recorder.output.read_text(encoding="utf-8").splitlines()
                    latest = json.loads(lines[-1])
                    if latest["reason"] == "STALE_FRAME":
                        break
                    time.sleep(0.02)
                self.assertEqual(latest["reason"], "STALE_FRAME")
                self.assertIsNone(latest["pose"])
            finally:
                server.shutdown()
                thread.join(timeout=1)
                capture.frames.put(self.marker_image())
                observations.stop()
                feed.stop()


if __name__ == "__main__":
    unittest.main()

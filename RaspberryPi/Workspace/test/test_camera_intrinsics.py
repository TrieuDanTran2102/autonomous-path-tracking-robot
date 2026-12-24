"""Offline calibration through the Pi command and its saved artifacts."""

import json
import tempfile
import unittest
import uuid
from pathlib import Path

import cv2
import numpy as np

from robot_pi.diagnostics.calibrate_camera import main
from robot_pi.vision.camera_intrinsics import load_intrinsics


class OfflineCalibrationTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        self.session_id = str(uuid.uuid4())
        self.version = str(uuid.uuid4())
        self.next_frame_id = 0
        self.mode = {"device": "camera-0", "width_px": None, "height_px": None,
                     "fps": None, "frame_width_px": 640, "frame_height_px": 480}
        session = self.root / "sessions" / self.session_id
        session.mkdir(parents=True)
        (session / "session.json").write_text(json.dumps({
            "schema_version": 1, "session_id": self.session_id,
            "camera_session_id": "camera-run", "camera_mode": self.mode,
            "created_time_ms": 1000,
        }), encoding="utf-8")
        (self.root / "chessboard.json").write_text(json.dumps({
            "schema_version": 1, "inner_corners_x": 7, "inner_corners_y": 5,
            "square_size_mm": 21.4,
        }), encoding="utf-8")

    def _board(self, shift_x=0, shift_y=0):
        square = 55
        board = np.full((6 * square, 8 * square), 255, np.uint8)
        for row in range(6):
            for column in range(8):
                if (row + column) % 2 == 0:
                    cv2.rectangle(board, (column * square, row * square),
                                  ((column + 1) * square, (row + 1) * square), 0, -1)
        source = np.float32([[0, 0], [439, 0], [439, 329], [0, 329]])
        target = np.float32([[95 + shift_x, 75 + shift_y],
                             [535 + shift_x, 65 + shift_y],
                             [525 + shift_x, 400 + shift_y],
                             [100 + shift_x, 390 + shift_y]])
        transform = cv2.getPerspectiveTransform(source, target)
        return cv2.warpPerspective(board, transform, (640, 480), borderValue=255)

    def _save(self, mode, image, selected=True):
        self.next_frame_id += 1
        capture_id = str(uuid.uuid4())
        folder = self.root / "sessions" / self.session_id / mode
        folder.mkdir(parents=True, exist_ok=True)
        self.assertTrue(cv2.imwrite(str(folder / f"{capture_id}.png"), image))
        record = {"schema_version": 1, "session_id": self.session_id,
                  "capture_id": capture_id, "mode": mode,
                  "camera_session_id": "camera-run", "frame_id": self.next_frame_id,
                  "capture_time_ms": 1000, "frame_width_px": 640,
                  "frame_height_px": 480, "file_name": f"{capture_id}.png",
                  "selected": selected}
        (folder / f"{capture_id}.json").write_text(json.dumps(record), encoding="utf-8")
        return capture_id

    def _run(self):
        return main(["--data-root", str(self.root), "--session-id", self.session_id,
                     "--version", self.version])

    def test_calibration_uses_only_training_images_and_writes_reloadable_intrinsics(self):
        used = [self._save("calibration", self._board(x, y))
                for x, y in ((0, 0), (6, 5), (-8, 4), (4, -7))]
        validation = self._save("validation", self._board(3, 4))
        excluded = self._save("calibration", self._board(0, 3), selected=False)
        missing_corners = self._save("validation", np.full((480, 640), 255, np.uint8))
        source_png = self.root / "sessions" / self.session_id / "calibration" / f"{used[0]}.png"
        original_png = source_png.read_bytes()

        self.assertEqual(self._run(), 0)
        output = self.root / "intrinsics" / self.version
        result = json.loads((output / "intrinsics.json").read_text(encoding="utf-8"))
        report = (output / "report.md").read_text(encoding="utf-8")
        self.assertEqual({item["capture_id"] for item in result["fit_sources"]}, set(used))
        self.assertNotIn(validation, {item["capture_id"] for item in result["fit_sources"]})
        self.assertEqual(result["board"]["square_size_mm"], 21.4)
        self.assertIn(validation, report)
        self.assertIn(excluded, report)
        self.assertIn(missing_corners, report)
        self.assertIn("VALIDATED_ONLY", report)
        rejected_record = json.loads((self.root / "sessions" / self.session_id /
                                      "validation" / f"{missing_corners}.json").read_text(encoding="utf-8"))
        self.assertIs(rejected_record["selected"], False)
        self.assertEqual(rejected_record["exclusion_reason"], "chessboard_corners_not_found")
        self.assertEqual(load_intrinsics(output / "intrinsics.json", self.mode).version,
                         self.version)
        with self.assertRaisesRegex(ValueError, "camera_mode_mismatch"):
            load_intrinsics(output / "intrinsics.json",
                            {**self.mode, "frame_width_px": 320})
        self.assertEqual(source_png.read_bytes(), original_png)
        self.version = str(uuid.uuid4())
        self.assertEqual(self._run(), 0)
        next_report = (self.root / "intrinsics" / self.version / "report.md").read_text(encoding="utf-8")
        self.assertIn(f"`{missing_corners}` | SKIPPED | chessboard_corners_not_found", next_report)

    def test_mismatched_camera_session_is_not_used_for_fit(self):
        good = self._save("calibration", self._board())
        wrong = self._save("calibration", self._board(5, 5))
        path = self.root / "sessions" / self.session_id / "calibration" / f"{wrong}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["camera_session_id"] = "some-other-camera-run"
        path.write_text(json.dumps(record), encoding="utf-8")

        self.assertEqual(self._run(), 0)
        output = self.root / "intrinsics" / self.version
        result = json.loads((output / "intrinsics.json").read_text(encoding="utf-8"))
        self.assertEqual([item["capture_id"] for item in result["fit_sources"]], [good])
        self.assertIn(wrong, (output / "report.md").read_text(encoding="utf-8"))

    def test_incomplete_metadata_is_reported_without_crashing_or_fitting_it(self):
        good = self._save("calibration", self._board())
        incomplete = self._save("calibration", self._board(4, 4))
        path = self.root / "sessions" / self.session_id / "calibration" / f"{incomplete}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        del record["capture_time_ms"]
        path.write_text(json.dumps(record), encoding="utf-8")

        self.assertEqual(self._run(), 0)
        output = self.root / "intrinsics" / self.version
        result = json.loads((output / "intrinsics.json").read_text(encoding="utf-8"))
        self.assertEqual([item["capture_id"] for item in result["fit_sources"]], [good])
        self.assertIn("metadata_or_camera_mode_mismatch",
                      (output / "report.md").read_text(encoding="utf-8"))

    def test_board_dimensions_must_be_measured_before_calibration(self):
        self._save("calibration", self._board())
        board_path = self.root / "chessboard.json"
        board = json.loads(board_path.read_text(encoding="utf-8"))
        board["square_size_mm"] = 0
        board_path.write_text(json.dumps(board), encoding="utf-8")

        self.assertEqual(self._run(), 2)
        self.assertFalse((self.root / "intrinsics" / self.version).exists())

    def test_validation_cannot_reuse_a_training_frame_under_another_capture_id(self):
        training = self._save("calibration", self._board())
        validation = self._save("validation", self._board())
        train_record = json.loads((self.root / "sessions" / self.session_id /
                                   "calibration" / f"{training}.json").read_text(encoding="utf-8"))
        validation_path = self.root / "sessions" / self.session_id / "validation" / f"{validation}.json"
        validation_record = json.loads(validation_path.read_text(encoding="utf-8"))
        validation_record["frame_id"] = train_record["frame_id"]
        validation_record["capture_time_ms"] = train_record["capture_time_ms"]
        validation_path.write_text(json.dumps(validation_record), encoding="utf-8")

        self.assertEqual(self._run(), 0)
        result = json.loads((self.root / "intrinsics" / self.version /
                             "intrinsics.json").read_text(encoding="utf-8"))
        row = next(row for row in result["validation"] if row["capture_id"] == validation)
        self.assertEqual((row["status"], row["reason"]),
                         ("REJECTED", "validation_reuses_fit_frame"))
        self.assertIs(json.loads(validation_path.read_text(encoding="utf-8"))["selected"], False)

    def test_failed_fit_reports_rejected_training_images_without_touching_validation(self):
        calibration = self._save("calibration", np.full((480, 640), 255, np.uint8))
        validation = self._save("validation", np.full((480, 640), 255, np.uint8))
        validation_path = self.root / "sessions" / self.session_id / "validation" / f"{validation}.json"

        self.assertEqual(self._run(), 2)
        output = self.root / "intrinsics" / self.version
        report = (output / "report.md").read_text(encoding="utf-8")
        self.assertIn(calibration, report)
        self.assertIn("chessboard_corners_not_found", report)
        self.assertFalse((output / "intrinsics.json").exists())
        self.assertIs(json.loads(validation_path.read_text(encoding="utf-8"))["selected"], True)


if __name__ == "__main__":
    unittest.main()

"""Standalone Stage 0 command: USB camera -> ArUco ID -> Pi terminal."""

from __future__ import annotations

import argparse
import sys
import time
from typing import TextIO

from robot_pi.camera.camera_service import CameraConfig, CameraFeed
from robot_pi.vision.aruco_scan import ArucoScanner


def _open_camera_native(config: CameraConfig):
    """Match the camera mode used by the working camera_probe command."""
    import cv2

    capture = cv2.VideoCapture(config.device)
    if not capture.isOpened():
        capture.release()
        raise RuntimeError(f"Cannot open camera {config.device}")
    return capture


def run_probe(feed: CameraFeed, *, seconds: float, max_frames: int | None = None,
              output: TextIO = sys.stdout, error: TextIO = sys.stderr) -> int:
    """Read each fresh preview frame once and write its detection result."""
    scanner = ArucoScanner()
    deadline = time.monotonic() + seconds
    last_frame_id = None
    frames_seen = 0
    feed.start()
    try:
        while time.monotonic() < deadline:
            failure = feed.failure()
            if failure is not None:
                print(f"CAMERA_ERROR: {failure}", file=error)
                return 2

            frame = feed.latest()
            if frame is None:
                if frames_seen:
                    print("CAMERA_NO_FRAME: camera stopped providing fresh frames", file=error)
                    return 2
                time.sleep(0.02)
                continue
            if frame.frame_id == last_frame_id:
                time.sleep(0.02)
                continue

            last_frame_id = frame.frame_id
            frames_seen += 1
            observations = scanner.scan(frame.image)
            if observations:
                for observation in observations:
                    print(f"MARKER_ID={observation.marker_id}", file=output, flush=True)
            else:
                print("NO_MARKER", file=output, flush=True)

            if max_frames is not None and frames_seen >= max_frames:
                break

        if frames_seen == 0:
            print("CAMERA_NO_FRAME: camera did not provide a frame", file=error)
            return 2
        return 0
    finally:
        feed.stop()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Print DICT_4X4_50 ArUco IDs from the Pi camera")
    parser.add_argument("--seconds", type=float, default=10.0,
                        help="time to observe camera frames (default: 10)")
    parser.add_argument("--frames", type=int, default=None,
                        help="stop after this many fresh frames")
    args = parser.parse_args(argv)
    if args.seconds <= 0 or args.frames is not None and args.frames <= 0:
        parser.error("--seconds and --frames must be positive")

    try:
        config = CameraConfig.from_env()
        feed = CameraFeed(config, opener=_open_camera_native)
        return run_probe(feed, seconds=args.seconds, max_frames=args.frames)
    except (ImportError, AttributeError, ValueError) as exc:
        print(f"ARUCO_SETUP_ERROR: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())

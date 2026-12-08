"""Quick, headless USB camera check on Pi; does not start UART or robot service."""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from robot_pi.app.paths import CAMERA_PROBE_OUTPUT


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="0", help="Video index or /dev/v4l/by-id path")
    parser.add_argument("--seconds", type=float, default=3.0)
    parser.add_argument("--output", type=Path, default=CAMERA_PROBE_OUTPUT)
    args = parser.parse_args()
    if not 0 < args.seconds <= 30:
        parser.error("--seconds must be within (0, 30]")
    print("Video devices:")
    for path in sorted(Path("/dev").glob("video*")):
        print(f"  {path}")
    for path in sorted(Path("/dev/v4l/by-id").glob("*")):
        print(f"  {path} -> {path.resolve()}")
    try:
        import cv2
    except ImportError as exc:
        print(f"OpenCV unavailable: {exc}", file=sys.stderr)
        return 2
    device = int(args.device) if args.device.isdecimal() else args.device
    capture = cv2.VideoCapture(device)
    if not capture.isOpened():
        capture.release()
        print(f"Cannot open camera {args.device}", file=sys.stderr)
        return 2
    print(f"Opened {args.device}; reading for {args.seconds:g} s")
    count = 0
    latest = None
    started = time.monotonic()
    try:
        while time.monotonic() - started < args.seconds:
            ok, frame = capture.read()
            if not ok:
                print("Camera read failed", file=sys.stderr)
                return 2
            latest = frame
            count += 1
    finally:
        capture.release()
    elapsed = time.monotonic() - started
    if latest is None:
        print("No frame received", file=sys.stderr)
        return 2
    height, width = latest.shape[:2]
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"Cannot create image directory {args.output.parent}: {exc}", file=sys.stderr)
        return 2
    if not cv2.imwrite(str(args.output), latest):
        print(f"Cannot save image to {args.output}", file=sys.stderr)
        return 2
    print(f"Frames: {count}; measured FPS: {count / elapsed:.1f}; size: {width}x{height}")
    print(f"Image: {args.output.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

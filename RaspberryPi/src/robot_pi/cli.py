"""Command-line entry points for calibration, protocol checks, and serving."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .config import load_config
from .http_api import serve
from .service import PiService
from .uart import PacketParser, crc8_autosar, encode
from .vision import PoseEstimator, create_homography, load_homography, pixel_to_world


def _corner(value: str) -> tuple[float, float]:
    try:
        x, y = value.split(",")
        return float(x), float(y)
    except (ValueError, AttributeError) as exc:
        raise argparse.ArgumentTypeError("Use pixel corner X,Y") from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="robot-pi")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="Run camera, read-only UART monitor, and HTTP API")
    run.add_argument("--config", type=Path, default=Path("config.example.yaml"))
    check = sub.add_parser("check", help="Validate config and protocol test vectors")
    check.add_argument("--config", type=Path, default=Path("config.example.yaml"))
    cal = sub.add_parser("calibrate", help="Save floor homography from four pixel corners")
    cal.add_argument("--corners", nargs=4, type=_corner, required=True,
                     metavar="X,Y", help="top-left top-right bottom-right bottom-left")
    cal.add_argument("--width-m", type=float, required=True)
    cal.add_argument("--height-m", type=float, required=True)
    cal.add_argument("--output", type=Path, required=True)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "calibrate":
        if args.output.suffix != ".npy":
            raise ValueError("Calibration output must end with .npy")
        matrix = create_homography(args.corners, args.width_m, args.height_m)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        np.save(args.output, matrix)
        print(json.dumps({"saved": str(args.output), "corners_world_m":
                          [pixel_to_world(matrix, point) for point in args.corners]}))
        return 0
    config = load_config(args.config)
    if args.command == "check":
        PoseEstimator(marker_id=config.marker_id, dictionary=config.dictionary,
                      homography=load_homography(config.homography_file),
                      offset_forward_m=config.offset_forward_m,
                      offset_left_m=config.offset_left_m,
                      filter_options=config.filter_options)
        expected = bytes.fromhex("AA01022301019E55")
        assert crc8_autosar(b"123456789") == 0xDF
        assert encode(1, 0x0123, 1) == expected
        assert list(PacketParser().feed(expected))[0].data == 0x0123
        print(json.dumps({"config": "valid", "protocol": "AA/CRC8-AUTOSAR verified",
                          "camera_source": config.source, "uart_enabled": config.uart_device is not None,
                          "motion_enabled": False}))
        return 0
    service = PiService(config)
    try:
        service.start()
        print(f"Robot Pi API: http://{config.http_host}:{config.http_port}/v1/health", flush=True)
        serve(service)
    except KeyboardInterrupt:
        pass
    finally:
        service.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

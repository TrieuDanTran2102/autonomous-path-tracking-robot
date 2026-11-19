"""Strict configuration for the Pi service; paths are relative to config file."""

from __future__ import annotations

import ipaddress
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


def _mapping(value: Any, name: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a mapping")
    return value


def _number(value: Any, name: str, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")
    if positive and value <= 0:
        raise ValueError(f"{name} must be positive")
    return float(value)


def _integer(value: Any, name: str, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")
    return value


@dataclass(frozen=True)
class Config:
    source: int | str
    width_px: int
    height_px: int
    fps: int
    retry_seconds: float
    dictionary: str
    marker_id: int
    offset_forward_m: float
    offset_left_m: float
    homography_file: Path | None
    filter_options: dict[str, float | int]
    http_host: str
    http_port: int
    http_token: str | None
    uart_device: str | None
    uart_baud_rate: int
    uart_read_timeout_s: float
    log_directory: Path


def load_config(path: str | Path) -> Config:
    path = Path(path).resolve()
    root = _mapping(yaml.safe_load(path.read_text(encoding="utf-8")), "config")
    if root.get("schema_version") != 1:
        raise ValueError("Unsupported schema_version; expected 1")
    camera = _mapping(root.get("camera"), "camera")
    aruco = _mapping(root.get("aruco"), "aruco")
    calibration = _mapping(root.get("calibration"), "calibration")
    filt = _mapping(root.get("pose_filter"), "pose_filter")
    http = _mapping(root.get("http"), "http")
    uart = _mapping(root.get("uart"), "uart")
    logging = _mapping(root.get("logging"), "logging")
    source = camera.get("source")
    if isinstance(source, bool) or not isinstance(source, (str, int)) or source == "":
        raise ValueError("camera.source must be a device index or video path")
    if isinstance(source, str) and not source.startswith("/dev/"):
        source = str((path.parent / source).resolve())
    dictionary = aruco.get("dictionary")
    if not isinstance(dictionary, str) or not dictionary.startswith("DICT_"):
        raise ValueError("aruco.dictionary must be a DICT_* name")
    homography = calibration.get("homography_file")
    if homography is not None and (not isinstance(homography, str) or not homography):
        raise ValueError("calibration.homography_file must be a path or null")
    host = http.get("host")
    if not isinstance(host, str) or not host:
        raise ValueError("http.host must be a host string")
    token = http.get("token")
    if token is not None and (not isinstance(token, str) or len(token) < 16):
        raise ValueError("http.token must have at least 16 characters")
    try:
        loopback = ipaddress.ip_address(host).is_loopback
    except ValueError:
        loopback = host == "localhost"
    if not loopback and token is None:
        raise ValueError("A token is required when HTTP is exposed outside loopback")
    device = uart.get("device")
    if device is not None and (not isinstance(device, str) or not device):
        raise ValueError("uart.device must be a path or null")
    filter_options: dict[str, float | int] = {}
    for key in ("position_alpha", "heading_alpha", "max_translation_speed_mps",
                "max_turn_speed_radps", "max_position_jump_m", "max_heading_jump_rad"):
        filter_options[key] = _number(filt.get(key), f"pose_filter.{key}", positive=True)
    for key in ("position_alpha", "heading_alpha"):
        if filter_options[key] > 1:
            raise ValueError(f"pose_filter.{key} must be <= 1")
    filter_options["lost_timeout_ms"] = _integer(filt.get("lost_timeout_ms"), "pose_filter.lost_timeout_ms", minimum=1)
    log_path = logging.get("directory")
    if not isinstance(log_path, str) or not log_path:
        raise ValueError("logging.directory must be a path")
    port = _integer(http.get("port"), "http.port", minimum=1)
    if port > 65535:
        raise ValueError("http.port must be <= 65535")
    return Config(
        source, _integer(camera.get("width_px"), "camera.width_px", minimum=1),
        _integer(camera.get("height_px"), "camera.height_px", minimum=1),
        _integer(camera.get("fps"), "camera.fps", minimum=1),
        _number(camera.get("retry_seconds"), "camera.retry_seconds", positive=True),
        dictionary, _integer(aruco.get("marker_id"), "aruco.marker_id"),
        _number(aruco.get("marker_offset_forward_m"), "aruco.marker_offset_forward_m"),
        _number(aruco.get("marker_offset_left_m"), "aruco.marker_offset_left_m"),
        (path.parent / homography).resolve() if homography else None,
        filter_options, host, port, token, device,
        _integer(uart.get("baud_rate"), "uart.baud_rate", minimum=1),
        _number(uart.get("read_timeout_s"), "uart.read_timeout_s", positive=True),
        (path.parent / log_path).resolve(),
    )

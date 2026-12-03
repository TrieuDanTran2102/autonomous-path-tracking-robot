"""Validate and persist mission uploads using their exact body digest."""

import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import tempfile
import threading

MAX_MISSION_BODY = 256 * 1024


def default_mission_directory(simulated=False):
    root = Path.home() / ".autonomous-path-tracking-robot"
    return root / ("simulator" if simulated else "robot") / "missions"


def _finite_number(value):
    if type(value) is int:
        try:
            return math.isfinite(value)
        except OverflowError:
            return False
    return type(value) is float and math.isfinite(value)


class InvalidMission(ValueError):
    pass


class MissionStore:
    def __init__(self, directory):
        self.directory = Path(directory)
        self._lock = threading.Lock()

    def accept(self, body, claimed_digest):
        digest = hashlib.sha256(body).hexdigest()
        if not hmac.compare_digest(digest.encode("ascii"), claimed_digest.encode("utf-8")):
            raise InvalidMission("hash_mismatch")
        try:
            payload = json.loads(body.decode("utf-8"))
        except (ValueError, RecursionError):
            raise InvalidMission("invalid_json") from None

        points = payload.get("waypoints") if isinstance(payload, dict) else None
        if not isinstance(points, list) or len(points) < 2:
            raise InvalidMission("at_least_two_waypoints_required")
        for index, point in enumerate(points):
            if not isinstance(point, dict) or type(point.get("index")) is not int or point["index"] != index:
                raise InvalidMission("invalid_waypoint_index")
            if not all(_finite_number(point.get(axis)) for axis in ("x_m", "y_m")):
                raise InvalidMission("invalid_waypoint_coordinates")
            speed = point.get("target_speed_mps")
            if not _finite_number(speed) or speed <= 0:
                raise InvalidMission("invalid_target_speed")

        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            destination = self.directory / (digest + ".json")
            if not destination.is_file():
                temporary = None
                try:
                    with tempfile.NamedTemporaryFile(dir=self.directory, delete=False) as stream:
                        temporary = Path(stream.name)
                        stream.write(body)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(temporary, destination)
                    temporary = None
                finally:
                    if temporary is not None:
                        temporary.unlink()
        return digest

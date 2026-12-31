"""Watch the camera pose, gz, wheel speed and the EKF estimate side by side, read-only.

    PI_API_TOKEN=<token> python3 -m robot_pi.diagnostics.watch_ekf [--host H] [--port P]
                                                                   [--interval S] [--once]

Each round prints four lines from four routes of a running Pi (`main.py`):

    camera:   GET /v1/pose               heading of the latest camera pose
    gz:       GET /v1/telemetry/imu      yaw rate, rad/s, + = turning left
    wheels:   GET /v1/telemetry/motors   rear wheel speeds, m/s
    estimate: GET /v1/pose/estimate      the Bộ lọc vị trí (EKF) output

It only reads: it never commands the robot. A failing route is reported in words (wrong
token, route missing on an old Pi build, Pi not reachable) instead of a traceback.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request


def fetch(host: str, port: int, path: str, token: str, timeout: float = 2.0):
    """(status, parsed JSON or None, problem text or None). status is None if unreachable."""
    request = urllib.request.Request(f"http://{host}:{port}{path}",
                                     headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            status, body = response.status, response.read()
    except urllib.error.HTTPError as error:
        status, body = error.code, error.read()
    except (urllib.error.URLError, OSError) as error:
        return None, None, f"cannot reach {host}:{port} ({getattr(error, 'reason', error)})"
    if not body.strip():
        return status, None, None
    try:
        data = json.loads(body)
    except ValueError:
        return status, None, f"HTTP {status} with a body that is not JSON"
    return status, data, None


def _problem(status: int | None, data, note: str | None) -> str | None:
    """Words for anything that is not a usable 200 or an expected 204; None when it is usable."""
    if status is None:
        return note
    if status == 204:
        return "204 (no sample yet)"
    if status == 401:
        return "401 unauthorized: PI_API_TOKEN is not the token of this Pi"
    if status == 404:
        return "404 not found: this Pi build lacks the route; copy the current robot_pi/ to the Pi"
    if status == 503:
        return f"503 {data.get('error') if isinstance(data, dict) else ''}".strip()
    if status != 200:
        return f"HTTP {status}"
    return note


def _camera(data) -> str:
    pose = (data.get("latest") or {}).get("pose")
    heading = "-" if not pose else f"{pose['heading_rad']:.3f}"
    return (f"state={data['state']} usable={data['usable']} heading={heading} "
            f"age={data['sample_age_ms']}ms")


def _gz(data) -> str:
    return f"yaw_rate={data['yaw_rate_rad_s']:+.3f} rad/s state={data['state']} age={data['age_ms']}ms"


def _wheels(data) -> str:
    speeds = data["wheel_speed_mps"]
    return f"RL={speeds['RL']:+.3f} RR={speeds['RR']:+.3f} m/s"


def _estimate(data) -> str:
    sources = data["sources"]
    return (f"x={data['x_m']:.3f} y={data['y_m']:.3f} heading={data['heading_rad']:.3f} "
            f"v={data['v_mps']:.3f} usable={data['usable']} age={data['age_ms']}ms "
            f"camera_age={data['camera_age_ms']}ms gyro={sources['gyro']} "
            f"wheel={sources['wheel']} camera={sources['camera']}")


ROWS = (
    ("camera", "/v1/pose", _camera),
    ("gz", "/v1/telemetry/imu", _gz),
    ("wheels", "/v1/telemetry/motors", _wheels),
    ("estimate", "/v1/pose/estimate", _estimate),
)


def render_round(host: str, port: int, token: str) -> list[str]:
    lines = []
    for label, path, describe in ROWS:
        status, data, note = fetch(host, port, path, token)
        text = _problem(status, data, note)
        if text is None:
            try:
                text = describe(data)
            except (KeyError, TypeError):
                text = f"unexpected answer: {json.dumps(data)[:120]}"
        lines.append(f"{label + ':':<10}{text}")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="localhost")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--interval", type=float, default=0.3)
    parser.add_argument("--once", action="store_true", help="print one round and exit")
    args = parser.parse_args(argv)
    token = os.environ.get("PI_API_TOKEN", "")
    if not token:
        print("error: set PI_API_TOKEN to the token in ~/.config/robot-pi/main.env", file=sys.stderr)
        return 2
    try:
        while True:
            print(time.strftime("%H:%M:%S"))
            print("\n".join(render_round(args.host, args.port, token)), flush=True)
            if args.once:
                return 0
            print()
            time.sleep(args.interval)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

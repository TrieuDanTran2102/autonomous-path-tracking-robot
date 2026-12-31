"""Exercise the simulator through terminal commands and real loopback HTTP."""

import errno
from concurrent.futures import ThreadPoolExecutor
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import RaspberryPi.Workspace.test.simulate_stm32 as simulate_stm32
from robot_pi.api.http_server import MOTOR_LINK_MAX_ACK_AGE_MS, PiHttpServer
from robot_pi.mission.mission_store import MAX_MISSION_BODY


class SimulatorTest(unittest.TestCase):
    def test_http_and_terminal_controls(self):
        token = "loopback-test-token"
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        # Use an ephemeral port during tests to avoid any running Pi service.
        command = ("from RaspberryPi.Workspace.test import simulate_stm32 as sim; "
                   "sim.PORT = 0; sim.main()")
        workspace = Path(__file__).resolve().parents[1]
        repository = workspace.parents[1]
        environment = {**os.environ, "PI_API_TOKEN": token,
                       "PI_SIM_MISSION_DIR": directory.name,
                       "PYTHONPATH": str(workspace)}
        with subprocess.Popen(
            [sys.executable, "-u", "-c", command],
            cwd=repository,
            env=environment,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True,
        ) as process:
            try:
                startup = process.stdout.readline()
                self.assertNotIn(token, startup)
                output = []
                drain = threading.Thread(target=lambda: output.extend(process.stdout), daemon=True)
                drain.start()
                address = re.search(r"0\.0\.0\.0:(\d+)", startup)
                self.assertIsNotNone(address, startup)
                base = f"http://127.0.0.1:{address.group(1)}"

                def request(path, bearer=None, *, data=None, headers=None):
                    headers = dict(headers or {})
                    if bearer is not None:
                        headers["Authorization"] = f"Bearer {bearer}"
                    with urlopen(Request(base + path, data=data, headers=headers), timeout=2) as reply:
                        return reply.status, reply.read()

                def get(path, bearer=None):
                    code, body = request(path, bearer)
                    self.assertEqual(code, 200)
                    return json.loads(body)

                def send(line):
                    process.stdin.write(line + "\n")
                    process.stdin.flush()

                def status():
                    return get("/v1/status", token)["motor_link"]

                def wait_for(predicate, read=status):
                    deadline = time.monotonic() + 4
                    while time.monotonic() < deadline:
                        sample = read()
                        if predicate(sample):
                            return sample
                        time.sleep(0.03)
                    self.fail(f"Status did not reach expected state: {sample}")

                ping = get("/v1/ping")
                self.assertIs(ping["ok"], True)
                self.assertIs(type(ping["pi_time_ms"]), int)
                for invalid in ("wrong-token", None):
                    with self.assertRaises(HTTPError) as error:
                        get("/v1/status", invalid)
                    self.assertEqual(error.exception.code, 401)
                    error.exception.close()
                self.assertEqual(status(), {"online": False, "heartbeat_ack_age_ms": None})
                telemetry_path = "/v1/telemetry/motors"
                command_path = "/v1/commands"
                mission_path = "/v1/mission"
                mission = {"waypoints": [
                    {"index": 0, "x_m": 1.23, "y_m": -4, "target_speed_mps": 0.1},
                    {"index": 1, "x_m": 4, "y_m": 5, "target_speed_mps": 0.25},
                ]}
                raw = json.dumps(mission).encode()
                digest = hashlib.sha256(raw).hexdigest()
                digest_header = {"X-Mission-SHA256": digest}

                def http_error(expected, error_name, *args, **kwargs):
                    with self.assertRaises(HTTPError) as error:
                        request(*args, **kwargs)
                    with error.exception as reply:
                        self.assertEqual(reply.code, expected)
                        self.assertEqual(json.load(reply)["error"], error_name)

                def command(name):
                    return request(command_path, token, data=json.dumps({"command": name}).encode())

                def telemetry():
                    return get(telemetry_path, token)

                self.assertEqual(request(telemetry_path, token), (204, b""))
                http_error(401, "unauthorized", telemetry_path, "wrong-token")
                http_error(401, "unauthorized", mission_path, "wrong-token", data=raw)
                http_error(401, "unauthorized", command_path, "wrong-token", data=b"{}")
                http_error(400, "hash_mismatch", mission_path, token, data=raw)
                http_error(413, "too_large", mission_path, token, data=b"x" * (MAX_MISSION_BODY + 1))
                for field, value, reason in (
                    ("index", 2, "invalid_waypoint_index"),
                    ("x_m", float("inf"), "invalid_waypoint_coordinates"),
                    ("target_speed_mps", False, "invalid_target_speed"),
                ):
                    bad_points = [dict(point) for point in mission["waypoints"]]
                    bad_points[1][field] = value
                    bad = json.dumps({"waypoints": bad_points}).encode()
                    http_error(400, reason, mission_path, token, data=bad,
                               headers={"X-Mission-SHA256": hashlib.sha256(bad).hexdigest()})
                http_error(400, "invalid_command", command_path, token, data=b'{"command":"IDLE"}')
                http_error(409, "heartbeat_unavailable", command_path, token,
                           data=b'{"command":"ARM"}')

                send("on")
                wait_for(lambda sample: sample["online"])
                http_error(409, "not_armed", command_path, token, data=b'{"command":"START"}')
                for name in ("ARM", "START", "STOP"):
                    self.assertEqual(command(name)[0], 202)

                # Leave one body incomplete while other handlers run on separate connections.
                held = http.client.HTTPConnection("127.0.0.1", int(address.group(1)), timeout=2)
                try:
                    held.putrequest("POST", mission_path)
                    held.putheader("Authorization", "Bearer " + token)
                    held.putheader("X-Mission-SHA256", digest)
                    held.putheader("Content-Length", str(len(raw)))
                    held.endheaders(raw[:1])
                    self.assertTrue(get("/v1/ping")["ok"])
                    self.assertTrue(status()["online"])
                    self.assertEqual(command("ARM")[0], 202)
                    self.assertEqual(request(telemetry_path, token), (204, b""))
                    with ThreadPoolExecutor(max_workers=2) as pool:
                        def upload():
                            return request(mission_path, token, data=raw, headers=digest_header)

                        for code, body in pool.map(lambda _: upload(), range(2)):
                            self.assertEqual(code, 200)
                            self.assertEqual(json.loads(body), {"accepted": True, "sha256": digest})
                    held.send(raw[1:])
                    with held.getresponse() as reply:
                        self.assertEqual(reply.status, 200)
                        self.assertEqual(json.load(reply), {"accepted": True, "sha256": digest})
                finally:
                    held.close()
                store = Path(directory.name)
                stored = store / (digest + ".json")
                self.assertEqual(list(store.iterdir()), [stored])
                self.assertEqual(stored.read_bytes(), raw)
                other = raw + b"\n"
                other_hash = hashlib.sha256(other).hexdigest()
                blocked = store / (other_hash + ".json")
                blocked.mkdir()
                http_error(500, "mission_storage_failed", mission_path, token, data=other,
                           headers={"X-Mission-SHA256": other_hash})
                self.assertEqual(set(store.iterdir()), {stored, blocked})

                send("speed normal")
                wait_for(lambda sample: sample is not None, read=lambda: (
                    json.loads(body) if (body := request(telemetry_path, token)[1]) else None
                ))
                self.assertEqual(telemetry()["wheel_speed_mps"], {"RL": 0.124, "RR": -0.12})
                send("speed zero")
                wait_for(lambda sample: sample["wheel_speed_mps"]["RL"] == 0, telemetry)
                send("speed missing")
                wait_for(lambda sample: sample["wheel_speed_mps"]["RL"] is None, telemetry)
                send("speed random")
                random_sample = wait_for(lambda sample: sample["wheel_speed_mps"]["RL"] is not None, telemetry)
                changed = wait_for(lambda sample: sample["sample_id"] > random_sample["sample_id"]
                                   and sample["wheel_speed_mps"] != random_sample["wheel_speed_mps"], telemetry)
                for sample in (random_sample, changed):
                    self.assertEqual(set(sample["wheel_speed_mps"]), {"RL", "RR"})
                    self.assertTrue(all(-0.5 <= speed <= 0.5 for speed in sample["wheel_speed_mps"].values()))
                send("speed off")
                time.sleep(0.15)
                last = telemetry()
                expired = wait_for(lambda sample: sample["age_ms"] >= 2000, telemetry)
                self.assertEqual(expired["sample_id"], last["sample_id"])
                self.assertTrue(status()["online"])
                self.assertTrue(get("/v1/ping")["ok"])
                send("speed normal")
                wait_for(lambda sample: sample["sample_id"] > last["sample_id"] and sample["age_ms"] < 500,
                         telemetry)

                imu_path = "/v1/telemetry/imu"
                http_error(401, "unauthorized", imu_path, "wrong-token")
                self.assertEqual(request(imu_path, token), (204, b""))   # no gyro samples yet

                def imu():
                    code, body = request(imu_path, token)
                    return json.loads(body) if body else None

                send("gyro normal")
                sample = wait_for(lambda value: value is not None, imu)
                self.assertEqual(sample["state"], 2)
                self.assertEqual(sample["yaw_rate_rad_s"], 0.1)
                self.assertLess(sample["age_ms"], 200)
                send("gyro zero")
                wait_for(lambda value: value is not None and value["yaw_rate_rad_s"] == 0, imu)
                send("gyro missing")
                wait_for(lambda value: value is None, imu)      # absent MPU: 204, not a stale value
                send("gyro normal")
                again = wait_for(lambda value: value is not None, imu)
                self.assertGreater(again["sample_id"], sample["sample_id"])
                send("gyro off")
                wait_for(lambda value: value is None, imu)      # too old after 200 ms
                send("gyro bogus")                              # unknown mode: help, nothing changes
                time.sleep(0.2)
                self.assertEqual(request(imu_path, token), (204, b""))

                time.sleep((MOTOR_LINK_MAX_ACK_AGE_MS + 100) / 1000)
                self.assertTrue(status()["online"])
                send("off")
                stale = wait_for(lambda sample: not sample["online"])
                self.assertGreaterEqual(stale["heartbeat_ack_age_ms"], MOTOR_LINK_MAX_ACK_AGE_MS)
                self.assertTrue(get("/v1/ping")["ok"])
                http_error(409, "heartbeat_unavailable", command_path, token,
                           data=b'{"command":"START"}')
                self.assertEqual(command("STOP")[0], 202)
                send("on")
                recovered = wait_for(lambda sample: sample["online"])
                self.assertLess(recovered["heartbeat_ack_age_ms"], MOTOR_LINK_MAX_ACK_AGE_MS)

                send("quit")
                self.assertEqual(process.wait(timeout=3), 0)
                drain.join(timeout=2)
                self.assertFalse(drain.is_alive())
                self.assertNotIn(token, "".join(output))
                with self.assertRaises(URLError):
                    get("/v1/ping")
            finally:
                if process.poll() is None:
                    process.kill()

    def test_server_without_motor_backends(self):
        with PiHttpServer(("127.0.0.1", 0), "test", lambda: 0) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                base = f"http://127.0.0.1:{server.server_port}"
                headers = {"Authorization": "Bearer test"}
                with urlopen(Request(base + "/v1/status", headers=headers), timeout=2) as reply:
                    self.assertIs(json.load(reply)["motor_link"]["online"], True)
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(base + "/v1/commands", headers=headers,
                                    data=b'{"command":"START"}'), timeout=2)
                with error.exception as reply:
                    self.assertEqual(reply.code, 503)
                    self.assertEqual(json.load(reply), {"error": "command_backend_unavailable"})
                with urlopen(Request(base + "/v1/telemetry/motors", headers=headers), timeout=2) as reply:
                    self.assertEqual((reply.status, reply.read()), (204, b""))
            finally:
                server.shutdown()
                thread.join()

    def test_port_in_use_reports_port(self):
        with patch.dict(os.environ, {"PI_API_TOKEN": "loopback-test-token"}):
            with patch.object(simulate_stm32, "PiHttpServer",
                              side_effect=OSError(errno.EADDRINUSE, "busy")):
                with self.assertRaisesRegex(SystemExit, r"port 8000: address already in use"):
                    simulate_stm32.main()


if __name__ == "__main__":
    unittest.main()

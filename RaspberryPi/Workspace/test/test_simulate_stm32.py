"""Exercise the simulator through terminal commands and real loopback HTTP."""

import errno
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import simulate_stm32
from http_server import MOTOR_LINK_MAX_ACK_AGE_MS


class SimulatorTest(unittest.TestCase):
    def test_http_and_terminal_controls(self):
        token = "loopback-test-token"
        # Use an ephemeral port during tests to avoid any running Pi service.
        command = "import simulate_stm32 as sim; sim.PORT = 0; sim.main()"
        with subprocess.Popen(
            [sys.executable, "-u", "-c", command],
            cwd=Path(__file__).resolve().parent,
            env={**os.environ, "PI_API_TOKEN": token},
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True,
        ) as process:
            try:
                startup = process.stdout.readline()
                self.assertNotIn(token, startup)
                address = re.search(r"0\.0\.0\.0:(\d+)", startup)
                self.assertIsNotNone(address, startup)
                base = f"http://127.0.0.1:{address.group(1)}"

                def get(path, bearer=None):
                    headers = {} if bearer is None else {"Authorization": f"Bearer {bearer}"}
                    with urlopen(Request(base + path, headers=headers), timeout=1) as reply:
                        self.assertEqual(reply.status, 200)
                        return json.load(reply)

                def send(line):
                    process.stdin.write(line + "\n")
                    process.stdin.flush()

                def status():
                    return get("/v1/status", token)["motor_link"]

                def wait_for(predicate):
                    deadline = time.monotonic() + 3
                    while time.monotonic() < deadline:
                        sample = status()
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

                send("on")
                wait_for(lambda sample: sample["online"])
                time.sleep((MOTOR_LINK_MAX_ACK_AGE_MS + 100) / 1000)
                self.assertTrue(status()["online"])
                send("off")
                stale = wait_for(lambda sample: not sample["online"])
                self.assertGreaterEqual(stale["heartbeat_ack_age_ms"], MOTOR_LINK_MAX_ACK_AGE_MS)
                self.assertTrue(get("/v1/ping")["ok"])
                send("on")
                recovered = wait_for(lambda sample: sample["online"])
                self.assertLess(recovered["heartbeat_ack_age_ms"], MOTOR_LINK_MAX_ACK_AGE_MS)

                send("quit")
                self.assertEqual(process.wait(timeout=3), 0)
                with self.assertRaises(URLError):
                    get("/v1/ping")
            finally:
                if process.poll() is None:
                    process.kill()

    def test_port_in_use_reports_port(self):
        with patch.dict(os.environ, {"PI_API_TOKEN": "loopback-test-token"}):
            with patch.object(simulate_stm32, "PiHttpServer",
                              side_effect=OSError(errno.EADDRINUSE, "busy")):
                with self.assertRaisesRegex(SystemExit, r"port 8000: address already in use"):
                    simulate_stm32.main()


if __name__ == "__main__":
    unittest.main()

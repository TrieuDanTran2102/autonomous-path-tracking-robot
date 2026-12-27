"""STM32 IMU frames: decoding, loss and reset rules, UART routing, HTTP route."""

import json
import threading
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from RaspberryPi.Workspace.test.motor_sequence_test import FakeSerial
from robot_pi.api.http_server import PiHttpServer
from robot_pi.uart.uart_frame import Status, StatusMsg, encode
from robot_pi.uart.uart_imu import (
    IMU_ABSENT, IMU_BUFFER_SIZE, IMU_CALIBRATING, IMU_MAX_AGE_S, IMU_READY, ImuTelemetry,
)
from robot_pi.uart.uart_protocol import UartProtocol


def gz(data, seq):
    return StatusMsg(Status.TELEMETRY_IMU_GZ_MRAD_S, data & 0xFFFF, seq)


def state(value):
    return StatusMsg(Status.TELEMETRY_IMU_STATE, value, 0)


class ImuTelemetryTest(unittest.TestCase):
    def test_payload_is_signed_int16_mrad_per_s_converted_to_rad_per_s(self):
        imu = ImuTelemetry()
        imu.accept_gz(gz(-1234, 1))
        self.assertEqual(imu.read()["yaw_rate_rad_s"], -1.234)
        imu.accept_gz(gz(1234, 2))
        self.assertEqual(imu.read()["yaw_rate_rad_s"], 1.234)
        imu.accept_gz(gz(-32768, 3))
        self.assertEqual(imu.read()["yaw_rate_rad_s"], -32.768)
        imu.accept_gz(gz(32767, 4))
        self.assertEqual(imu.read()["yaw_rate_rad_s"], 32.767)

    def test_no_sample_means_nothing_to_read(self):
        imu = ImuTelemetry()
        self.assertIsNone(imu.read())
        imu.accept_state(state(IMU_READY))
        self.assertIsNone(imu.read())           # ready, but no gz yet

    def test_latest_sample_expires_after_200_ms(self):
        imu = ImuTelemetry()
        with patch("robot_pi.uart.uart_imu.time.monotonic", return_value=10.0):
            imu.accept_gz(gz(100, 1))
        with patch("robot_pi.uart.uart_imu.time.monotonic", return_value=10.0 + IMU_MAX_AGE_S - 0.05):
            reply = imu.read()
            self.assertEqual((reply["sample_id"], reply["state"]), (1, IMU_READY))
            self.assertAlmostEqual(reply["age_ms"], 150, delta=1)   # float rounding
        with patch("robot_pi.uart.uart_imu.time.monotonic", return_value=10.0 + IMU_MAX_AGE_S + 0.05):
            self.assertIsNone(imu.read())

    def test_duplicate_frame_is_ignored_and_gaps_are_counted(self):
        imu = ImuTelemetry()
        imu.accept_gz(gz(1, 10))
        imu.accept_gz(gz(2, 10))                # same seq: a repeat, not a new sample
        self.assertEqual(imu.read()["sample_id"], 1)
        imu.accept_gz(gz(3, 11))
        self.assertEqual(imu.lost, 0)
        imu.accept_gz(gz(4, 14))                # 12 and 13 never arrived
        self.assertEqual(imu.lost, 2)
        self.assertEqual(imu.read()["sample_id"], 3)

    def test_seq_wraps_from_255_to_1_without_counting_a_loss(self):
        imu = ImuTelemetry()
        imu.accept_gz(gz(1, 254))
        imu.accept_gz(gz(2, 255))
        imu.accept_gz(gz(3, 1))
        self.assertEqual(imu.lost, 0)
        imu.accept_gz(gz(4, 3))                 # 2 missing across the wrap point
        self.assertEqual(imu.lost, 1)

    def test_seq_zero_is_reserved_and_ignored(self):
        imu = ImuTelemetry()
        imu.accept_gz(gz(1, 0))
        self.assertIsNone(imu.read())

    def test_recalibration_or_loss_clears_samples_but_never_reuses_ids(self):
        for not_ready in (IMU_CALIBRATING, IMU_ABSENT):
            imu = ImuTelemetry()
            imu.accept_gz(gz(1, 5))
            imu.accept_gz(gz(2, 6))
            imu.accept_state(state(not_ready))
            self.assertIsNone(imu.read())
            self.assertEqual(imu.samples_since(0), [])
            imu.accept_state(state(IMU_READY))
            imu.accept_gz(gz(3, 1))             # the STM32 restarted its counter
            self.assertEqual(imu.lost, 0)       # a reset is not a loss
            self.assertEqual(imu.read()["sample_id"], 3)

    def test_unknown_state_value_is_ignored(self):
        imu = ImuTelemetry()
        imu.accept_gz(gz(1, 5))
        imu.accept_state(state(7))
        self.assertEqual(imu.read()["state"], IMU_READY)

    def test_buffer_is_bounded_and_samples_since_returns_only_newer(self):
        imu = ImuTelemetry()
        total = IMU_BUFFER_SIZE + 44
        for index in range(total):
            imu.accept_gz(gz(index, index % 255 + 1))
        everything = imu.samples_since(0)
        self.assertEqual(len(everything), IMU_BUFFER_SIZE)
        self.assertEqual(everything[0].sample_id, total - IMU_BUFFER_SIZE + 1)
        self.assertEqual(everything[-1].sample_id, total)
        newer = imu.samples_since(total - 3)
        self.assertEqual([sample.sample_id for sample in newer], [total - 2, total - 1, total])
        self.assertEqual(imu.samples_since(total), [])

    def test_clear_drops_everything(self):
        imu = ImuTelemetry()
        imu.accept_gz(gz(1, 1))
        imu.clear()
        self.assertIsNone(imu.read())
        self.assertEqual(imu.samples_since(0), [])


class ImuUartRoutingTest(unittest.TestCase):
    def test_frames_from_the_wire_reach_the_imu_and_not_the_wheels(self):
        with UartProtocol(serial_factory=FakeSerial) as uart:
            replies = uart._ser._replies
            replies.put(encode(Status.TELEMETRY_IMU_STATE, 2, 0))
            replies.put(encode(Status.TELEMETRY_IMU_GZ_MRAD_S, (-250) & 0xFFFF, 9))
            deadline = time.monotonic() + 2
            reading = None
            while reading is None and time.monotonic() < deadline:
                reading = uart.read_imu_telemetry()
                time.sleep(0.01)
            self.assertEqual(reading["yaw_rate_rad_s"], -0.25)
            self.assertEqual(reading["state"], IMU_READY)
            self.assertEqual([sample.yaw_rate_rad_s for sample in uart.imu_samples_since(0)], [-0.25])
            self.assertIsNone(uart.read_motor_telemetry())
            uart.clear_imu_telemetry()
            self.assertIsNone(uart.read_imu_telemetry())


class ImuHttpRouteTest(unittest.TestCase):
    def test_route_needs_token_and_returns_204_without_sample(self):
        samples = [None]
        with PiHttpServer(("127.0.0.1", 0), "tok", lambda: 0,
                          read_imu_telemetry=lambda: samples[0]) as server:
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                url = f"http://127.0.0.1:{server.server_port}/v1/telemetry/imu"

                def get(token):
                    headers = {"Authorization": f"Bearer {token}"} if token else {}
                    with urlopen(Request(url, headers=headers), timeout=2) as reply:
                        return reply.status, reply.read()

                for token in (None, "wrong"):
                    with self.assertRaises(HTTPError) as error:
                        get(token)
                    self.assertEqual(error.exception.code, 401)
                    error.exception.close()
                self.assertEqual(get("tok"), (204, b""))
                samples[0] = {"sample_id": 4, "age_ms": 7, "state": 2, "yaw_rate_rad_s": 0.5}
                code, body = get("tok")
                self.assertEqual((code, json.loads(body)), (200, samples[0]))
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()

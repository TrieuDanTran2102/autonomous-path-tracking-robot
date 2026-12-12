"""Encoder log regression checks against the application's existing parser."""

import unittest
from types import SimpleNamespace

from com_gui import (
    CSV_COLUMNS,
    SampleBuilder,
    SerialReader,
    _is_ch340_port,
    parse_hex_payload,
    parse_encoder_line,
    sample_csv_row,
    sample_with_robot_state,
)
from motion_model import RobotState
from usb_port import is_robot_usb_port


class EncoderParserTests(unittest.TestCase):
    def test_native_usb_cdc_port_detection(self):
        self.assertTrue(is_robot_usb_port(SimpleNamespace(
            description="STM32 Robot Encoder USB CDC", product=None,
            vid=0x0483, pid=0x5740)))
        self.assertTrue(is_robot_usb_port(SimpleNamespace(
            description="USB Serial Device", product=None,
            vid=0x0483, pid=0x5740)))
        self.assertFalse(is_robot_usb_port(SimpleNamespace(
            description="USB-SERIAL CH340", product=None,
            vid=0x1A86, pid=0x7523)))

    def test_ch340_port_detection(self):
        self.assertTrue(_is_ch340_port(SimpleNamespace(
            description="USB-SERIAL CH340", manufacturer="wch.cn",
            product=None, hwid="USB VID:PID=1A86:7523", vid=0x1A86)))
        self.assertTrue(_is_ch340_port(SimpleNamespace(
            description="USB Serial", manufacturer=None,
            product=None, hwid="CH341", vid=None)))
        self.assertFalse(_is_ch340_port(SimpleNamespace(
            description="STM32 Virtual COM Port", manufacturer="STMicroelectronics",
            product=None, hwid="USB VID:PID=0483:5740", vid=0x0483)))

    def test_hex_command_parser(self):
        expected = b"start\r\n"
        self.assertEqual(parse_hex_payload("73 74 61 72 74 0D 0A"), expected)
        self.assertEqual(parse_hex_payload("73746172740D0A"), expected)
        self.assertEqual(parse_hex_payload("0x73, 0x74, 0x61, 0x72, 0x74, 0x0D, 0x0A"), expected)
        with self.assertRaises(ValueError):
            parse_hex_payload("7 3")
        with self.assertRaises(ValueError):
            parse_hex_payload("GG")

    def test_serial_text_adds_crlf_and_hex_bytes_are_exact(self):
        class FakeSerial:
            is_open = True

            def __init__(self):
                self.writes = []

            def write(self, payload):
                self.writes.append(payload)

            def flush(self):
                pass

        reader = SerialReader("COM_TEST", 115200)
        fake = FakeSerial()
        reader._serial = fake
        self.assertIsNone(reader.send_command("start"))
        self.assertIsNone(reader.send_bytes(b"\x73\x74"))
        self.assertEqual(fake.writes, [b"start\r\n", b"\x73\x74"])

    def test_signed_period_and_firmware_time_delta(self):
        builder = SampleBuilder()
        first = parse_encoder_line(
            "[    421086] INFO: encoder rear: RL total=942106, period=341; "
            "RR total=1082417, period=353", builder)
        second = parse_encoder_line(
            "[    421186] INFO: encoder rear: RL total=942072, period=-34; "
            "RR total=1082452, period=35", builder)
        self.assertIsNotNone(first)
        self.assertEqual(first.rl_speed, 3410)
        self.assertEqual(first.rr_speed, 3530)
        self.assertIsNotNone(second)
        self.assertEqual(second.rl_speed, -340)
        self.assertEqual(second.rr_speed, 350)
        self.assertIsNone(parse_encoder_line("[421286] INFO: encoder rear: RL total=", builder))

    def test_extended_firmware_metrics_are_parsed(self):
        sample = parse_encoder_line(
            "[ 5000] INFO: encoder rear: RL total=3760, period=376, "
            "rpm_x100=10532, speed_mm_s=358; RR total=-3780, period=-378, "
            "rpm_x100=-10588, speed_mm_s=-360", SampleBuilder())
        self.assertIsNotNone(sample)
        self.assertAlmostEqual(sample.rl_rpm, 105.32)
        self.assertAlmostEqual(sample.rl_speed_mps, 0.358)
        self.assertAlmostEqual(sample.rr_rpm, -105.88)
        self.assertAlmostEqual(sample.rr_speed_mps, -0.360)

    def test_rad_s_and_firmware_ema_are_parsed(self):
        sample = parse_encoder_line(
            "[ 5100] INFO: encoder rear: RL total=4136, period=376, "
            "rpm_x100=10532, rpm_ema_x100=8000, rad_s_x1000=11029, "
            "rad_s_ema_x1000=8378, speed_mm_s=358, speed_ema_mm_s=272; "
            "RR total=4158, period=378, rpm_x100=10588, rpm_ema_x100=8100, "
            "rad_s_x1000=11088, rad_s_ema_x1000=8482, speed_mm_s=360, "
            "speed_ema_mm_s=276", SampleBuilder())
        self.assertIsNotNone(sample)
        self.assertAlmostEqual(sample.rl_rpm, 105.32)
        self.assertAlmostEqual(sample.rl_rpm_filtered, 80.0)
        self.assertAlmostEqual(sample.rl_rad_s, 11.029)
        self.assertAlmostEqual(sample.rl_rad_s_filtered, 8.378)
        self.assertAlmostEqual(sample.rl_speed_mps_filtered, 0.272)
        self.assertAlmostEqual(sample.rr_rpm_filtered, 81.0)
        self.assertAlmostEqual(sample.rr_rad_s_filtered, 8.482)
        self.assertAlmostEqual(sample.rr_speed_mps_filtered, 0.276)

    def test_legacy_single_left_log_updates_rl_channel(self):
        builder = SampleBuilder()
        first = parse_encoder_line(
            "[ 1000] INFO: encoder left: total=5000, delta=38", builder)
        second = parse_encoder_line(
            "[ 1100] INFO: encoder left: total=5376, delta=39", builder)

        self.assertIsNotNone(first)
        self.assertEqual(first.rl_speed, 0)
        self.assertEqual(first.rr_speed, 0)
        self.assertIsNotNone(second)
        self.assertEqual(second.rl_period, 376)
        self.assertEqual(second.rl_speed, 3760)
        self.assertEqual(second.rr_speed, 0)

    def test_legacy_single_right_log_updates_rr_channel(self):
        builder = SampleBuilder()
        parse_encoder_line(
            "[ 2000] INFO: encoder right: total=8000, delta=37", builder)
        sample = parse_encoder_line(
            "[ 2100] INFO: encoder right: total=8378, delta=38", builder)

        self.assertIsNotNone(sample)
        self.assertEqual(sample.rl_speed, 0)
        self.assertEqual(sample.rr_period, 378)
        self.assertEqual(sample.rr_speed, 3780)

    def test_csv_row_captures_confirmed_duties_mode_limit_and_targets(self):
        robot = RobotState()
        robot.connection(True)
        robot.ingest("[ 900] INFO: duties: FL=96%, FR=95%, RL=97%, RR=98%")
        robot.ingest("[ 901] INFO: limit updated: 100%")
        robot.ingest("[ 902] INFO: command accepted: start left, duty=97%")

        sample = parse_encoder_line(
            "[ 1000] INFO: encoder rear: RL total=376, period=376; "
            "RR total=0, period=0", SampleBuilder())
        self.assertIsNotNone(sample)
        recorded = sample_with_robot_state(sample, robot)
        values = sample_csv_row(recorded, recorded.time_s)
        self.assertEqual(len(values), len(CSV_COLUMNS))
        row = dict(zip(CSV_COLUMNS, values))

        self.assertEqual(row["capture_time_s"], "0.000")
        self.assertEqual(row["mode"], "start left")
        self.assertEqual(row["pwm_limit_pct"], 100)
        self.assertEqual(row["rl_duty_pct"], 97)
        self.assertEqual(row["rr_duty_pct"], 98)
        self.assertEqual(row["rl_target_pct"], "97.000")
        self.assertEqual(row["rr_target_pct"], "0.000")
        self.assertAlmostEqual(float(row["rl_rpm_raw"]), 105.322, places=3)
        self.assertAlmostEqual(float(row["rl_rpm_filtered"]), 105.322, places=3)
        self.assertAlmostEqual(float(row["rl_rad_s_raw"]), 11.029308, places=6)
        self.assertAlmostEqual(float(row["rl_speed_m_s_raw"]), 0.358452, places=6)
        self.assertAlmostEqual(float(row["rl_speed_m_s_filtered"]), 0.358452, places=6)


if __name__ == "__main__":
    unittest.main()

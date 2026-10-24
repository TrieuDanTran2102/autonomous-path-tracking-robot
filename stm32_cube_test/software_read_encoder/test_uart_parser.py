"""Encoder log regression checks against the application's existing parser."""

import unittest

from com_gui import SampleBuilder, parse_encoder_line


class EncoderParserTests(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()

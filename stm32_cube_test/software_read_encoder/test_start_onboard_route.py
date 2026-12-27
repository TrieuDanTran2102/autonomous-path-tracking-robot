"""Checks the console commands start_onboard_route.py sends, without a COM port."""

import unittest

from start_onboard_route import commands, parse_args


class StartOnboardRouteTest(unittest.TestCase):
    def test_tour_with_settings_then_loop(self):
        args = parse_args(["--tour", "--loop", "--forward-ms", "5000", "--turn-ms", "750",
                           "--back-ms", "1500"])
        self.assertEqual(commands(args), [
            "route set mode open",
            "route set fwd 5000", "route set turnms 750", "route set back 1500",
            "route show", "route tour loop",
        ])

    def test_square_loops_by_default(self):
        args = parse_args(["--square", "--forward-ms", "10000", "--pause-ms", "1000"])
        self.assertEqual(commands(args), ["route set mode open", "route set fwd 10000",
                                          "route set pause 1000", "route show",
                                          "route square loop"])
        self.assertEqual(commands(parse_args(["--square", "--once"]))[-1], "route square")
        with self.assertRaises(SystemExit):
            parse_args(["--square", "--tour"])

    def test_zigzag_open_loop_and_closed_loop(self):
        args = parse_args(["--zigzag", "--duty", "70", "--turn-duty", "100",
                           "--forward-ms", "10000", "--pause-ms", "1000"])
        self.assertEqual(commands(args), [
            "route set mode open", "route set duty 70", "route set tduty 100",
            "route set fwd 10000", "route set pause 1000", "route show", "route zigzag loop"])
        self.assertEqual(commands(parse_args(["--zigzag", "--closed-loop"]))[0], "route set mode p")
        for argv in (["--zigzag", "--square"], ["--zigzag", "--duty", "0"],
                     ["--zigzag", "--turn-duty", "101"], ["--closed-loop"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                parse_args(argv)

    def test_inner_percent(self):
        self.assertEqual(commands(parse_args(["--tour", "--inner-pct", "-100"]))[1],
                         "route set inner -100")
        for bad in ("-101", "101"):
            with self.subTest(bad=bad), self.assertRaises(SystemExit):
                parse_args(["--tour", "--inner-pct", bad])

    def test_defaults_and_stop(self):
        self.assertEqual(commands(parse_args([])), ["route demo"])
        self.assertEqual(commands(parse_args(["--tour"])),
                         ["route set mode open", "route show", "route tour loop"])
        self.assertEqual(commands(parse_args(["--tour", "--once"]))[-1], "route tour")
        self.assertEqual(commands(parse_args(["--stop"])), ["route stop"])
        self.assertEqual(commands(parse_args(["--status"])), ["route status"])

    def test_every_command_fits_the_console_line(self):
        args = parse_args(["--tour", "--loop", "--speed-rpm", "500", "--turn-rpm", "500", "--inner-pct", "-100",
                           "--duty", "100", "--turn-duty", "100", "--closed-loop",
                           "--forward-ms", "10000", "--turn-ms", "10000",
                           "--back-ms", "10000", "--pause-ms", "5000"])
        self.assertTrue(all(len(command) <= 31 for command in commands(args)))

    def test_rejects_out_of_range_and_tour_options_without_tour(self):
        for argv in (["--tour", "--forward-ms", "99"], ["--tour", "--speed-rpm", "501"],
                     ["--tour", "--pause-ms", "5001"], ["--loop"], ["--once"],
                     ["--tour", "--once", "--loop"], ["--forward-ms", "5000"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                parse_args(argv)


if __name__ == "__main__":
    unittest.main()

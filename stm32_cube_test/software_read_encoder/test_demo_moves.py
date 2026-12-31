"""Checks the console commands demo_moves.py would send, without a COM port."""

import unittest

from demo_moves import CONSOLE_LINE_MAX, build_moves, console_script, main, parse_args


def commands(*argv):
    args = parse_args(list(argv))
    return [command for command, _ in console_script(args, build_moves(args))]


class DemoMovesTest(unittest.TestCase):
    def test_left_route_spin(self):
        self.assertEqual(commands("--route", "left", "--pause-s", "0"), [
            "stop", "p gain 0.0200 0.0200",
            "p target 150 150", "p on",
            "p target -200 200",
            "p target 150 150",
            "p off", "stop",
        ])

    def test_right_arc_and_pauses(self):
        sent = commands("--route", "right", "--turn-mode", "arc", "--turn-rpm", "250")
        self.assertIn("p target 250 50", sent)
        self.assertEqual(sent.count("p target 0 0"), 2, "a pause between each move, not after the last")
        self.assertEqual(sent.count("p on"), 1)
        self.assertEqual(sent[-2:], ["p off", "stop"])

    def test_timing_goes_to_the_move_command(self):
        args = parse_args(["--route", "forward", "--forward-s", "1.5"])
        script = console_script(args, build_moves(args))
        self.assertEqual(script[3], ("p on", 1.5))

    def test_every_route_fits_the_console_line(self):
        for route in ("forward", "reverse", "left", "right", "demo", "square", "tour"):
            for mode in ("spin", "arc"):
                with self.subTest(route=route, mode=mode):
                    sent = commands("--route", route, "--turn-mode", mode,
                                    "--speed-rpm", "500", "--turn-rpm", "500", "--kp", "0.05")
                    self.assertTrue(all(len(c) <= CONSOLE_LINE_MAX for c in sent))
                    self.assertEqual(sent[-2:], ["p off", "stop"])

    def test_square_has_four_left_turns(self):
        self.assertEqual(commands("--route", "square").count("p target -200 200"), 4)

    def test_tour_route(self):
        args = parse_args(["--route", "tour", "--forward-s", "5", "--turn-s", "0.8",
                           "--pause-s", "0"])
        script = console_script(args, build_moves(args))
        self.assertEqual(script[2:-2], [
            ("p target 150 150", 0.0), ("p on", 5.0),
            ("p target -200 200", 0.8),
            ("p target 150 150", 5.0),
            ("p target 200 -200", 0.8),
            ("p target 150 150", 5.0),
            ("p target -200 200", 1.6),
        ])
        args = parse_args(["--route", "tour", "--rotate180-s", "1.9"])
        self.assertEqual(build_moves(args)[-1].seconds, 1.9)

    def test_repeat_runs_the_route_again_after_a_pause(self):
        sent = commands("--route", "left", "--repeat", "3")
        self.assertEqual(sent.count("p target -200 200"), 3)
        self.assertEqual(sent.count("p on"), 1)
        self.assertEqual(sent[-2:], ["p off", "stop"])
        # 3 moves x 3 loops = 9 moves, a pause before each but the first.
        self.assertEqual(sent.count("p target 0 0"), 8)

    def test_repeat_forever_keeps_going(self):
        from itertools import islice

        from demo_moves import run_commands
        args = parse_args(["--route", "tour", "--repeat", "0"])
        stream = list(islice(run_commands(args, build_moves(args)), 200))
        self.assertGreater(stream[-1][2], 5, "--repeat 0 must keep looping")
        self.assertNotIn("p off", [command for command, _, _ in stream])

    def test_run_commands_matches_the_finite_script(self):
        from demo_moves import run_commands
        args = parse_args(["--route", "demo", "--repeat", "2"])
        moves = build_moves(args)
        self.assertEqual([(c, w) for c, w, _ in run_commands(args, moves)],
                         console_script(args, moves))

    def test_rejects_unsafe_values(self):
        for argv in (["--speed-rpm", "0"], ["--speed-rpm", "501"], ["--turn-s", "0"],
                     ["--forward-s", "11"], ["--rotate180-s", "0"], ["--repeat", "-1"], ["--kp", "0.06"], ["--arc-inner", "1"]):
            with self.subTest(argv=argv), self.assertRaises(SystemExit):
                parse_args(argv)

    def test_dry_run_opens_no_port(self):
        self.assertEqual(main(["--route", "demo", "--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()

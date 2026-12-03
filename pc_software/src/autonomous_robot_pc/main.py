"""Application entry point."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

from autonomous_robot_pc import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Autonomous robot PC desktop application")
    parser.add_argument("--config", type=Path, required=True, help="Path to the config directory")
    parser.add_argument("--demo", action="store_true", help="Start with simulated camera frames")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.config.is_dir():
        raise SystemExit(f"Config directory does not exist: {args.config}")
    from autonomous_robot_pc.gui import run_gui

    logging.basicConfig(level=logging.INFO)
    run_gui(args.config.resolve(), demo=args.demo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

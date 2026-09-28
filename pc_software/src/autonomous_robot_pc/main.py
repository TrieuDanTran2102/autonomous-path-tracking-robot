"""Application entry point."""

from __future__ import annotations

import argparse
from pathlib import Path

from autonomous_robot_pc import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Autonomous robot PC application skeleton")
    parser.add_argument("--config", type=Path, required=True, help="Path to the config directory")
    parser.add_argument("--version", action="version", version=__version__)
    return parser


def main() -> int:
    args = build_parser().parse_args()
    if not args.config.is_dir():
        raise SystemExit(f"Config directory does not exist: {args.config}")
    print(f"PC software skeleton {__version__}; config={args.config.resolve()}")
    print("TODO: initialize camera, localization, path sender and telemetry monitor.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

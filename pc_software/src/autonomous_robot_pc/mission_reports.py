"""Save the reports of finished missions from the Pi into one folder per run.

    <root>/<run_id>/<run_id>.csv            every control tick
                    <run_id>_waypoints.csv  start pose and waypoints
                    <run_id>.svg            planned path against driven path
                    <run_id>_report.json    state, reason, plot_mission_run numbers

`<root>` is `mission_reports/` at the root of the repository. The PC asks, the Pi never calls
the PC: `sync_mission_reports` lists the runs the Pi keeps and downloads those not saved yet,
so a report is not lost when the PC was off or offline while the mission ended.

A run folder appears only when every file has arrived and matches the size and SHA-256 the Pi
announced: files are collected in `.incoming-<run_id>/` and the folder is renamed at the end.

Run it by hand, once or repeatedly:

    python -m autonomous_robot_pc.mission_reports --host 192.168.1.50 --token <token> [--watch 5]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from autonomous_robot_pc.communication.http_client import RUN_ID, PiError, PiHttpClient

PI_API_PORT = 8000
FILE_NAME = re.compile(
    r"(?P<run>run_\d{8}_\d{6}_[0-9a-f]{8})(?:_waypoints\.csv|_report\.json|\.csv|\.svg)")
SHA256 = re.compile(r"[0-9a-f]{64}")
REPORT_SUFFIX = "_report.json"


@dataclass(frozen=True)
class SyncResult:
    saved: tuple[str, ...] = ()
    failed: dict[str, str] = field(default_factory=dict)


def default_root() -> Path:
    """`mission_reports/` beside `config/` when run from a repository checkout."""
    repository = Path(__file__).resolve().parents[3]
    base = repository if (repository / "config").is_dir() else Path.cwd()
    return base / "mission_reports"


def sync_mission_reports(client: PiHttpClient, root: Path) -> SyncResult:
    """Download every run the Pi lists that `root` does not hold yet, oldest first.

    A `PiError` from the list request propagates; a run that cannot be saved is reported in
    `failed` and tried again at the next call.
    """
    root = Path(root)
    saved: list[str] = []
    failed: dict[str, str] = {}
    for run_id in reversed(client.list_mission_runs()):
        if not RUN_ID.fullmatch(run_id) or (root / run_id).is_dir():
            continue
        try:
            _save_run(client, root, run_id)
        except (PiError, OSError, ValueError) as exc:
            failed[run_id] = str(exc)
        else:
            saved.append(run_id)
    return SyncResult(tuple(saved), failed)


def _checked_files(run_id: str, manifest: dict) -> list[dict]:
    files = manifest["files"]
    names = [entry["name"] for entry in files]
    for entry in files:
        match = FILE_NAME.fullmatch(entry["name"])
        if match is None or match["run"] != run_id:
            raise ValueError(f"unexpected file name from the Pi: {entry['name']!r}")
        if entry["size"] < 0 or SHA256.fullmatch(entry["sha256"]) is None:
            raise ValueError(f"invalid size or checksum for {entry['name']}")
    if len(set(names)) != len(names) or f"{run_id}{REPORT_SUFFIX}" not in names:
        raise ValueError("the Pi's file list repeats a name or lacks the report")
    return files


def _save_run(client: PiHttpClient, root: Path, run_id: str) -> None:
    files = _checked_files(run_id, client.read_mission_run(run_id))
    root.mkdir(parents=True, exist_ok=True)
    staging = root / f".incoming-{run_id}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir()
    try:
        for entry in files:
            data = client.download_mission_file(run_id, entry["name"])
            if len(data) != entry["size"] or hashlib.sha256(data).hexdigest() != entry["sha256"]:
                raise ValueError(f"{entry['name']} does not match the size or checksum the Pi sent")
            (staging / entry["name"]).write_bytes(data)
        os.replace(staging, root / run_id)
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", required=True, help="IP address of the Raspberry Pi")
    parser.add_argument("--port", type=int, default=PI_API_PORT)
    parser.add_argument("--token", default=os.environ.get("PI_API_TOKEN", ""),
                        help="Pi API token (default: environment variable PI_API_TOKEN)")
    parser.add_argument("--root", type=Path, default=None,
                        help=f"folder that receives one folder per run (default: {default_root()})")
    parser.add_argument("--watch", type=float, default=None, metavar="SECONDS",
                        help="keep asking the Pi every SECONDS instead of once")
    args = parser.parse_args(argv)
    if not args.token:
        parser.error("give --token or set PI_API_TOKEN")
    root = args.root or default_root()
    status = 0
    while True:
        try:
            with PiHttpClient(args.host, args.port, args.token) as client:
                result = sync_mission_reports(client, root)
        except PiError as error:
            print(f"Cannot read the mission runs: {error}", file=sys.stderr)
            status = 1
        else:
            status = 1 if result.failed else 0
            for run_id in result.saved:
                print(f"Saved {root / run_id}")
            for run_id, reason in result.failed.items():
                print(f"Could not save {run_id}: {reason}", file=sys.stderr)
        if args.watch is None:
            return status
        time.sleep(max(args.watch, 1.0))


if __name__ == "__main__":
    raise SystemExit(main())

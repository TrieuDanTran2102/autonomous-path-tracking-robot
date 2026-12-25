"""Record accepted pose samples per camera session, outside the source tree.

Layout under the ArUco data directory (decision D13, kept apart from the image
`sessions/`):

    pose_sessions/<camera_session_id>/pose.jsonl    one line per accepted sample
    pose_sessions/<camera_session_id>/session.json  start, end, counters

Recording must never block or reject a pose: every file error is absorbed,
logged once per transition and surfaced through `storage_ok`.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import threading
import time
from pathlib import Path
from typing import Callable

log = logging.getLogger(__name__)

POSE_SESSIONS_DIR = "pose_sessions"
POSE_FILE = "pose.jsonl"
SESSION_FILE = "session.json"
# Provisional guesses (see .scratch/overhead-camera-pc/deferred-work.md), not measured.
MAX_SESSION_BYTES = 50 * 1024 * 1024
MAX_SESSIONS_KEPT = 20


class PoseStore:
    """File recorder driven by `PoseIntake`; every call is cheap and never raises.

    `data_root` is the ArUco data directory, or None when it cannot be
    determined (then nothing is recorded and `storage_ok` is false). `opener`
    replaces `open` so tests can inject a failing disk.
    """

    def __init__(self, data_root: Path | None, *,
                 wall_clock: Callable[[], float] = time.time,
                 max_session_bytes: int = MAX_SESSION_BYTES,
                 max_sessions: int = MAX_SESSIONS_KEPT,
                 opener: Callable = open):
        self._base = None if data_root is None else Path(data_root) / POSE_SESSIONS_DIR
        self._wall_clock = wall_clock
        self._max_bytes = max_session_bytes
        self._max_sessions = max_sessions
        self._open = opener
        self._lock = threading.Lock()
        self._dir: Path | None = None
        self._file = None
        self._meta: dict | None = None
        self._meta_dirty = False
        self._bytes = 0
        self._last_error: Exception | None = None
        self._faults: set[str] = set() if self._base is not None else {"no_data_directory"}
        self._reported_ok = not self._faults
        if self._faults:
            log.warning("Pose recording is off: no usable ArUco data directory")
            self._reported_ok = False

    @property
    def directory(self) -> Path | None:
        """Where sessions are recorded, or None when no data directory is usable."""
        return self._base

    @property
    def storage_ok(self) -> bool:
        return not self._faults and not (self._meta or {}).get("truncated", False)

    # -- calls from PoseIntake ------------------------------------------------

    def begin_session(self, session_id: str, started_at_ms: int) -> None:
        with self._lock:
            self._close_file()
            self._meta = {
                "camera_session_id": session_id, "started_at_ms": started_at_ms,
                "ended_at_ms": None, "end_reason": None,
                "samples": {}, "rejected": {}, "truncated": False,
            }
            self._dir = None if self._base is None else self._base / session_id
            self._bytes = 0
            self._faults.discard("pose")
            self._meta_dirty = True
            self._write_meta()
            self._prune(keep=session_id)
            self._report()

    def resume_session(self) -> None:
        with self._lock:
            if self._meta is not None:
                self._meta["ended_at_ms"] = None
                self._meta["end_reason"] = None
                self._meta_dirty = True
                self._write_meta()
                self._report()

    def record_sample(self, entry: dict) -> None:
        with self._lock:
            if self._meta is None:
                return
            counts = self._meta["samples"]
            counts[entry["status"]] = counts.get(entry["status"], 0) + 1
            self._meta_dirty = True
            if "meta" in self._faults:
                self._write_meta()   # retry, so a repaired disk is noticed without a flush
            self._write_sample(entry)
            self._report()

    def count_rejection(self, code: str) -> None:
        with self._lock:
            if self._meta is not None:
                counts = self._meta["rejected"]
                counts[code] = counts.get(code, 0) + 1
                self._meta_dirty = True

    def end_session(self, reason: str, ended_at_ms: int) -> None:
        with self._lock:
            if self._meta is not None:
                self._meta["ended_at_ms"] = ended_at_ms
                self._meta["end_reason"] = reason
                self._meta_dirty = True
                self._flush_locked()

    def flush(self) -> None:
        with self._lock:
            self._flush_locked()

    def close(self) -> None:
        with self._lock:
            self._flush_locked()
            self._close_file()

    # -- internals (lock held) ------------------------------------------------

    def _write_sample(self, entry: dict) -> None:
        if self._dir is None or self._meta["truncated"]:
            return
        line = json.dumps(entry, separators=(",", ":")) + "\n"
        try:
            if self._file is None:
                self._dir.mkdir(parents=True, exist_ok=True)
                path = self._dir / POSE_FILE
                self._bytes = path.stat().st_size if path.exists() else 0
                self._file = self._open(path, "a", encoding="utf-8")
            size = len(line.encode("utf-8"))
            if self._bytes + size > self._max_bytes:
                self._meta["truncated"] = True
                return
            self._file.write(line)
            self._bytes += size
            self._faults.discard("pose")
        except OSError as exc:
            self._fail("pose", exc)

    def _flush_locked(self) -> None:
        if self._file is not None:
            try:
                if not self._dir.is_dir():
                    raise FileNotFoundError(f"{self._dir} disappeared")
                self._file.flush()
            except OSError as exc:
                self._fail("pose", exc)
                self._meta_dirty = True   # rewrite session.json, which recreates the directory
        if self._meta_dirty:
            self._write_meta()
        self._report()

    def _write_meta(self) -> None:
        if self._dir is None:
            return
        target = self._dir / SESSION_FILE
        temporary = target.with_name(SESSION_FILE + ".tmp")
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            with self._open(temporary, "w", encoding="utf-8") as handle:
                handle.write(json.dumps(self._meta, indent=2))
            os.replace(temporary, target)
        except OSError as exc:
            self._fail("meta", exc)
            return
        self._faults.discard("meta")
        self._meta_dirty = False

    def _fail(self, kind: str, exc: OSError) -> None:
        self._faults.add(kind)
        if kind == "pose":
            self._close_file()
        log.debug("pose storage %s fault: %s", kind, exc, exc_info=True)
        self._last_error = exc

    def _report(self) -> None:
        """One log line per ok/not-ok transition, however many samples fail in between."""
        ok = self.storage_ok
        if ok == self._reported_ok:
            return
        self._reported_ok = ok
        if ok:
            log.info("Pose storage is writing again")
        elif (self._meta or {}).get("truncated"):
            log.warning("Pose session reached %d bytes; no more samples are recorded for it",
                        self._max_bytes)
        else:
            log.warning("Pose storage failed; poses are still accepted but not recorded: %s",
                        self._last_error)

    def _close_file(self) -> None:
        handle, self._file = self._file, None
        if handle is not None:
            try:
                handle.close()
            except OSError:
                pass

    def _prune(self, keep: str) -> None:
        """Delete the oldest sessions this store created once more than the limit exist."""
        if self._base is None:
            return
        try:
            found = []
            for directory in self._base.iterdir():
                try:
                    meta = json.loads((directory / SESSION_FILE).read_text(encoding="utf-8"))
                    found.append((meta["started_at_ms"], directory.name, directory))
                except (OSError, ValueError, KeyError, TypeError):
                    continue  # not ours or unreadable: never delete what we cannot identify
            found.sort(key=lambda item: item[:2])
            excess = len(found) - self._max_sessions
            for _started, name, directory in found:
                if excess <= 0:
                    break
                if name != keep:
                    shutil.rmtree(directory, ignore_errors=True)
                    excess -= 1
        except OSError:
            log.warning("Pose session cleanup failed", exc_info=True)

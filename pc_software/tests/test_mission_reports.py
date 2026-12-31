"""Mission reports travel from the Pi's real HTTP server into one folder per run on the PC."""

from __future__ import annotations

import hashlib
import importlib
import json
import threading
from pathlib import Path

import pytest
import requests

from autonomous_robot_pc import mission_reports
from autonomous_robot_pc.communication.http_client import PiError, PiHttpClient
from autonomous_robot_pc.mission_reports import sync_mission_reports

WORKSPACE = Path(__file__).resolve().parents[2] / "RaspberryPi" / "Workspace"
TOKEN = "secret"
OLDER, NEWER = "run_20261228_080000_aaaaaaaa", "run_20261228_090000_bbbbbbbb"


@pytest.fixture
def pi(monkeypatch, tmp_path):
    """A real PiHttpServer serving `pi.directory`, with a way to write finished runs there."""
    monkeypatch.syspath_prepend(str(WORKSPACE))
    http_server = importlib.import_module("robot_pi.api.http_server")
    follower = importlib.import_module("robot_pi.follower.path_follower")
    recorder_module = importlib.import_module("robot_pi.follower.run_recorder")
    report = importlib.import_module("robot_pi.follower.run_report")
    directory = tmp_path / "pi_runs"
    directory.mkdir()
    server = http_server.PiHttpServer(("127.0.0.1", 0), TOKEN,
                                      mission_runs=report.RunArchive(directory))
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02},
                              daemon=True)
    thread.start()

    class Pi:
        port = server.server_address[1]
        root = tmp_path / "mission_reports"

        def finish_run(self, run_id, state="DONE", reason="mission_complete"):
            """Write the files a mission leaves: a short drive from (0,0) to (0.5,0)."""
            points = [(0.5, 0.0)]
            recorder = recorder_module.RunRecorder(directory, "a" * 64, points, (0.0, 0.0),
                                                   run_id=run_id)
            info = dict(camera_x_m=None, camera_y_m=None, camera_heading_rad=None,
                        camera_age_ms=None, gyro_ok=None, wheel_ok=None)
            for step in range(6):
                command = follower.WheelCommand(30, 30, "DRIVE", 0, 0.5 - step * 0.1, 0.0)
                recorder.record({"x_m": step * 0.1, "y_m": 0.01 * step, "heading_rad": 0.0},
                                None, command, info)
            recorder.close(state, reason)
            status = {"state": state, "reason": reason, "stop_confirmed": True,
                      "mission_sha256": "a" * 64, "pose_source": "ekf", "waypoint_count": 1,
                      "waypoint_index": 0, "started_at_ms": 1, "ended_at_ms": 2}
            report.write_run_report(directory, run_id, status, points)

        def client(self, **kwargs):
            return PiHttpClient("127.0.0.1", self.port, TOKEN, **kwargs)

    yield Pi()
    server.shutdown()
    server.server_close()
    thread.join(2)


def test_a_finished_mission_arrives_as_a_folder_with_four_files(pi):
    pi.finish_run(OLDER)
    with pi.client() as client:
        result = sync_mission_reports(client, pi.root)
    assert result.saved == (OLDER,) and result.failed == {}
    saved = sorted(path.name for path in (pi.root / OLDER).iterdir())
    assert saved == [f"{OLDER}.csv", f"{OLDER}.svg", f"{OLDER}_report.json",
                     f"{OLDER}_waypoints.csv"]
    report = json.loads((pi.root / OLDER / f"{OLDER}_report.json").read_text(encoding="utf-8"))
    assert (report["state"], report["reason"]) == ("DONE", "mission_complete")
    assert report["metrics"]["ticks"] == 6
    assert "<svg" in (pi.root / OLDER / f"{OLDER}.svg").read_text(encoding="utf-8")
    assert not list(pi.root.glob(".incoming-*"))


def test_each_run_is_downloaded_once_and_new_runs_are_picked_up(pi):
    pi.finish_run(OLDER)
    with pi.client() as client:
        assert sync_mission_reports(client, pi.root).saved == (OLDER,)
        assert sync_mission_reports(client, pi.root).saved == ()
        pi.finish_run(NEWER, "STOPPED", "operator_stop")
        assert sync_mission_reports(client, pi.root).saved == (NEWER,)
    assert sorted(path.name for path in pi.root.iterdir()) == [OLDER, NEWER]


def test_a_folder_the_pc_already_holds_is_not_overwritten(pi):
    pi.finish_run(OLDER)
    (pi.root / OLDER).mkdir(parents=True)
    (pi.root / OLDER / "mine.txt").write_text("keep", encoding="utf-8")
    with pi.client() as client:
        assert sync_mission_reports(client, pi.root).saved == ()
    assert [path.name for path in (pi.root / OLDER).iterdir()] == ["mine.txt"]


def test_a_corrupted_download_leaves_no_folder_and_is_retried(pi):
    pi.finish_run(OLDER)
    session = requests.Session()
    corrupt = {"on": True}

    def transport(method, url, **kwargs):
        response = session.request(method, url, **kwargs)
        if corrupt["on"] and kwargs.get("params", {}).get("file", "").endswith(".svg"):
            response._content = response.content + b"x"
        return response

    with pi.client(transport=transport) as client:
        result = sync_mission_reports(client, pi.root)
        assert result.saved == () and list(result.failed) == [OLDER]
        assert "checksum" in result.failed[OLDER]
        assert not pi.root.exists() or list(pi.root.iterdir()) == []   # no half-saved run
        corrupt["on"] = False
        assert sync_mission_reports(client, pi.root).saved == (OLDER,)


def test_one_bad_run_does_not_block_the_next(pi):
    pi.finish_run(OLDER)
    pi.finish_run(NEWER)
    session = requests.Session()

    def transport(method, url, **kwargs):
        response = session.request(method, url, **kwargs)
        if OLDER in url and "file" in kwargs.get("params", {}):
            response._content = b"garbage"
        return response

    with pi.client(transport=transport) as client:
        result = sync_mission_reports(client, pi.root)
    assert result.saved == (NEWER,) and list(result.failed) == [OLDER]


def test_the_folder_is_empty_handed_when_the_pi_has_no_runs(pi):
    with pi.client() as client:
        result = sync_mission_reports(client, pi.root)
    assert result.saved == () and result.failed == {}
    assert not pi.root.exists()


def test_a_wrong_token_is_an_error_not_a_silent_empty_sync(pi):
    with PiHttpClient("127.0.0.1", pi.port, "wrong") as client:
        with pytest.raises(PiError) as caught:
            sync_mission_reports(client, pi.root)
    assert caught.value.kind == "unauthorized"


class ScriptedClient:
    """Answers like a Pi, but with lists and file names chosen by the test."""

    def __init__(self, runs, manifest, files=None):
        self._runs, self._manifest, self._files = runs, manifest, files or {}

    def list_mission_runs(self):
        return self._runs

    def read_mission_run(self, run_id):
        return self._manifest

    def download_mission_file(self, run_id, name):
        return self._files[name]


def entry(name, data=b"x"):
    return {"name": name, "size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


@pytest.mark.parametrize("name", [
    "../escape.csv", "..\\escape.csv", f"{NEWER}.csv", "run_20261228_080000_aaaaaaaa.exe",
    "/etc/passwd", f"{OLDER}/../x.csv", "C:\\x.csv",
])
def test_a_file_name_that_could_escape_the_run_folder_is_refused(tmp_path, name):
    manifest = {"run_id": OLDER, "files": [entry(f"{OLDER}_report.json"), entry(name)]}
    client = ScriptedClient([OLDER], manifest, {f"{OLDER}_report.json": b"x", name: b"x"})
    result = sync_mission_reports(client, tmp_path / "reports")
    assert result.saved == () and list(result.failed) == [OLDER]
    assert not (tmp_path / "reports" / OLDER).exists()
    assert not (tmp_path / "escape.csv").exists()


def test_a_run_without_its_report_is_refused(tmp_path):
    manifest = {"run_id": OLDER, "files": [entry(f"{OLDER}.csv")]}
    client = ScriptedClient([OLDER], manifest, {f"{OLDER}.csv": b"x"})
    assert list(sync_mission_reports(client, tmp_path).failed) == [OLDER]


def test_an_odd_run_id_in_the_list_is_skipped_without_a_request(tmp_path):
    client = ScriptedClient(["../../evil", "run_x"], {"run_id": "?", "files": []})
    result = sync_mission_reports(client, tmp_path)
    assert result.saved == () and result.failed == {}


def test_the_client_refuses_an_odd_run_id_before_sending_anything(pi):
    with pi.client() as client:
        for bad in ("../x", "run_x", f"{OLDER}/y", f"{OLDER}?file=a"):
            with pytest.raises(PiError) as caught:
                client.read_mission_run(bad)
            assert caught.value.kind == "bad_config"
            with pytest.raises(PiError):
                client.download_mission_file(bad, "x")


def test_the_command_line_saves_once_and_prints_the_folder(pi, capsys):
    pi.finish_run(OLDER)
    code = mission_reports.main(["--host", "127.0.0.1", "--port", str(pi.port),
                                 "--token", TOKEN, "--root", str(pi.root)])
    assert code == 0
    assert str(pi.root / OLDER) in capsys.readouterr().out
    assert (pi.root / OLDER / f"{OLDER}_report.json").is_file()


def test_the_command_line_reports_an_unreachable_pi(tmp_path, capsys):
    code = mission_reports.main(["--host", "127.0.0.1", "--port", "9", "--token", TOKEN,
                                 "--root", str(tmp_path)])
    assert code == 1
    assert "Cannot read the mission runs" in capsys.readouterr().err

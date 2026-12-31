"""Mission history: status classes, accuracy numbers, the table and its place in the dashboard."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from PySide6 import QtWidgets

from autonomous_robot_pc.gui import RobotApp
from autonomous_robot_pc.mission_history_panel import COLUMNS, MissionHistoryPanel, cells
from autonomous_robot_pc.mission_reports import SyncResult
from autonomous_robot_pc.monitoring.mission_history import (
    MissionHistory,
    classify,
    hausdorff_m,
    load_record,
    summary_line,
)

OLDER, NEWER = "run_20261228_130000_aaaaaaaa", "run_20261228_131000_bbbbbbbb"
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10"/></svg>'


def make_run(root: Path, run_id=OLDER, *, state="DONE", reason="mission_complete",
             stop_confirmed=True, drive=None, waypoints=((0.5, 0.0),), start=(0.0, 0.0),
             waypoint_index=0, metrics="auto", plot=True, csv_file=True, extra=None) -> Path:
    """A report folder as `mission_reports.py` saves it. `drive` is the list of (x, y, heading_err)."""
    folder = root / run_id
    folder.mkdir(parents=True)
    drive = drive if drive is not None else [(0.1 * i, 0.0, 1.0) for i in range(6)]
    if metrics == "auto":
        metrics = {"duration_s": 5.0, "ticks": len(drive), "turns": 1, "cte_max_m": 0.04,
                   "cte_mean_m": 0.02, "end_error_m": 0.05} if drive else None
    report = {
        "schema": 1, "run_id": run_id, "state": state, "reason": reason,
        "stop_confirmed": stop_confirmed, "mission_sha256": "a" * 64, "pose_source": "ekf",
        "waypoint_count": len(waypoints), "waypoint_index": waypoint_index,
        "started_at_ms": 1_798_437_670_000, "ended_at_ms": 1_798_437_675_000,
        "waypoints": [{"x_m": x, "y_m": y} for x, y in waypoints],
        "recorder_fault": None, "start_pose": {"x_m": start[0], "y_m": start[1]},
        "end_line": f"{state},{reason}", "metrics": metrics, "plot": plot, "report_error": None,
        **(extra or {}),
    }
    (folder / f"{run_id}_report.json").write_text(json.dumps(report), encoding="utf-8")
    if csv_file:
        lines = ["t_s,x_m,y_m,heading_deg,mode,heading_error_deg"]
        lines += [f"{i * 0.1:.1f},{x},{y},90,DRIVE,{err}" for i, (x, y, err) in enumerate(drive)]
        lines.append(f"# end,{state},{reason}")
        (folder / f"{run_id}.csv").write_text("\n".join(lines), encoding="utf-8")
    if plot:
        (folder / f"{run_id}.svg").write_text(SVG, encoding="utf-8")
    return folder


# ---- status and source -----------------------------------------------------------------------

@pytest.mark.parametrize("state, reason, confirmed, label, source, level", [
    ("DONE", "mission_complete", True, "Hoàn thành", "", "ok"),
    ("STOPPED", "operator_stop", None, "Bị dừng tay", "Người vận hành", "info"),
    ("STOPPED", "pose_unusable", True, "Lỗi", "PC (camera, pose)", "error"),
    ("STOPPED", "camera_session_changed", True, "Lỗi", "PC (camera, pose)", "error"),
    ("STOPPED", "ekf_stalled", True, "Lỗi", "Pi", "error"),
    ("STOPPED", "runner_exception", True, "Lỗi", "Pi", "error"),
    ("STOPPED", "motor_link_lost", True, "Lỗi", "STM32 / UART", "error"),
    ("STOPPED", "uart_start_ERR_UART_SYNC_REQUIRED", True, "Lỗi", "STM32 / UART", "error"),
    ("STOPPED", "turning_wrong_way", True, "Lỗi", "Bộ bám đường", "error"),
    ("STOPPED", "moving_away_from_waypoint", True, "Lỗi", "Bộ bám đường", "error"),
    ("STOPPED", "no_progress", True, "Lỗi", "Bộ bám đường", "error"),
    ("STOPPED", "mission_timeout", True, "Lỗi", "Bộ bám đường", "error"),
    ("STOPPED", "something_new", True, "Lỗi", "Không rõ", "error"),
    ("RUNNING", None, None, "Chưa rõ", "Không rõ", "unknown"),
    (None, None, None, "Chưa rõ", "Không rõ", "unknown"),
])
def test_status_and_source_follow_the_pi_reason(state, reason, confirmed, label, source, level):
    outcome = classify(state, reason, confirmed)
    assert (outcome.label, outcome.source, outcome.level) == (label, source, level)


def test_an_unconfirmed_stop_is_a_warning_except_for_an_operator_stop():
    assert classify("DONE", "mission_complete", True).warning is None
    assert classify("DONE", "mission_complete", False).warning
    assert classify("STOPPED", "no_progress", None).warning
    assert classify("STOPPED", "operator_stop", None).warning is None   # the STOP command owns it
    assert classify("STOPPED", "operator_stop", False).warning


# ---- accuracy numbers ------------------------------------------------------------------------

def test_hausdorff_sees_a_driven_segment_the_vehicle_left_out():
    plan = [(0, 0), (1, 0), (1, 1)]
    perfect = [(0, 0), (0.5, 0), (1, 0), (1, 0.5), (1, 1)]
    assert hausdorff_m(plan, perfect) < 0.02
    skipped = [(0, 0), (0.5, 0), (1, 0)]                  # never drove the second segment
    assert hausdorff_m(plan, skipped) == pytest.approx(1.0, abs=0.02)
    off = [(x, 0.3) for x in (0, 0.5, 1)] + [(1.3, 0.5), (1, 1)]
    assert hausdorff_m(plan, off) >= 0.29                 # a detour is a cross-track error too


def test_a_record_carries_the_pi_numbers_and_the_csv_numbers(tmp_path):
    drive = [(0.0, 0.0, 5.0), (0.2, 0.01, -30.0), (0.4, 0.0, 12.0), (0.5, 0.0, 2.0)]
    make_run(tmp_path, drive=drive)
    record = load_record(tmp_path / OLDER)
    assert (record.outcome.label, record.waypoints_reached, record.waypoint_count) == (
        "Hoàn thành", 1, 1)
    assert (record.end_error_m, record.cte_mean_m, record.cte_max_m, record.turns) == (
        0.05, 0.02, 0.04, 1)
    assert record.duration_s == 5.0 and record.pose_source == "ekf"
    assert record.max_heading_error_deg == 30.0
    assert record.hausdorff_m < 0.05
    assert record.length_ratio == pytest.approx(1.0, abs=0.01)
    assert record.plot_path == tmp_path / OLDER / f"{OLDER}.svg"
    assert record.started_at is not None and record.problems == ()


def test_a_stopped_run_counts_only_the_waypoints_before_the_target_it_died_on(tmp_path):
    make_run(tmp_path, state="STOPPED", reason="pose_unusable", waypoints=((0.2, 0), (0.5, 0), (0.8, 0)),
             waypoint_index=1)
    record = load_record(tmp_path / OLDER)
    assert (record.waypoints_reached, record.waypoint_count) == (1, 3)


def test_a_run_without_ticks_still_gets_a_row_with_empty_numbers(tmp_path):
    make_run(tmp_path, state="STOPPED", reason="uart_start_ERR", drive=[], metrics=None,
             plot=False, csv_file=False)
    record = load_record(tmp_path / OLDER)
    assert record.outcome.source == "STM32 / UART"
    assert None in (record.end_error_m, record.hausdorff_m, record.plot_path)
    assert record.duration_s == 5.0            # falls back to the Pi's start and end times


def test_a_broken_report_is_a_row_not_a_crash(tmp_path):
    folder = tmp_path / OLDER
    folder.mkdir()
    (folder / f"{OLDER}_report.json").write_text("{not json", encoding="utf-8")
    record = load_record(folder)
    assert record.outcome.label == "Báo cáo hỏng" and record.problems
    assert load_record(tmp_path / "not_a_run") is None
    (tmp_path / NEWER).mkdir()
    assert load_record(tmp_path / NEWER) is None          # no report yet


def test_a_damaged_csv_keeps_the_pi_numbers(tmp_path):
    make_run(tmp_path)
    (tmp_path / OLDER / f"{OLDER}.csv").write_text("t_s,x_m\n0,abc", encoding="utf-8")
    record = load_record(tmp_path / OLDER)
    assert record.end_error_m == 0.05 and record.hausdorff_m is None and record.problems


def test_pi_side_problems_are_listed(tmp_path):
    make_run(tmp_path, extra={"recorder_fault": "disk full", "report_error": "ValueError: x"})
    assert len(load_record(tmp_path / OLDER).problems) == 2


def test_history_lists_new_folders_newest_first_and_loads_each_once(tmp_path):
    history = MissionHistory(tmp_path)
    assert history.refresh() == [] and history.records() == []     # no folder yet
    make_run(tmp_path, OLDER)
    assert [r.run_id for r in history.refresh()] == [OLDER]
    make_run(tmp_path, NEWER)
    assert [r.run_id for r in history.refresh()] == [NEWER]
    assert history.refresh() == []
    assert [r.run_id for r in history.records()] == [NEWER, OLDER]


def test_summary_line_names_status_source_and_end_error(tmp_path):
    make_run(tmp_path, state="STOPPED", reason="turning_wrong_way")
    line = summary_line(load_record(tmp_path / OLDER))
    assert "Lỗi" in line and "Bộ bám đường" in line and "turning_wrong_way" in line
    assert "5.0 cm" in line and OLDER in line


# ---- the table -------------------------------------------------------------------------------

@pytest.fixture
def qapp(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_the_table_shows_newest_first_with_status_text_and_colour(qapp, tmp_path):
    make_run(tmp_path, OLDER)
    make_run(tmp_path, NEWER, state="STOPPED", reason="pose_unusable")
    panel = MissionHistoryPanel(tmp_path)
    assert panel.table.rowCount() == 2
    assert [panel.table.item(r, 2).text() for r in range(2)] == ["Lỗi", "Hoàn thành"]
    assert panel.table.item(0, 3).text() == "PC (camera, pose)"
    assert panel.table.item(0, 2).foreground().color().name() == "#e5484d"
    assert panel.table.item(1, 2).foreground().color().name() == "#2ecc71"
    assert panel.table.horizontalHeaderItem(2).text() == "Trạng thái"
    assert not panel.empty_label.isVisibleTo(panel)
    assert len(cells(panel.records[0])) == len(COLUMNS)


def test_an_empty_history_says_so(qapp, tmp_path):
    panel = MissionHistoryPanel(tmp_path / "nothing_yet")
    assert panel.table.rowCount() == 0
    assert panel.empty_label.isVisibleTo(panel) and not panel.table.isVisibleTo(panel)


def test_a_warning_shows_in_the_status_cell_and_the_details(qapp, tmp_path):
    make_run(tmp_path, stop_confirmed=False)
    panel = MissionHistoryPanel(tmp_path)
    assert panel.table.item(0, 2).text().startswith("⚠")
    panel.table.selectRow(0)
    assert "STOP" in panel.detail.toPlainText() and OLDER in panel.detail.toPlainText()


def test_selecting_a_row_shows_its_plot_and_details(qapp, tmp_path):
    make_run(tmp_path, OLDER)
    make_run(tmp_path, NEWER, plot=False)
    panel = MissionHistoryPanel(tmp_path)
    panel.table.selectRow(1)                    # OLDER, has a plot
    assert panel.selected_run_id() == OLDER
    assert panel.plot.has_plot and "mission_complete" in panel.detail.toPlainText()
    panel.table.selectRow(0)                    # NEWER, no plot
    assert not panel.plot.has_plot and "Không có hình" in panel.detail.toPlainText()


def test_the_details_are_split_into_titled_compartments(qapp, tmp_path):
    make_run(tmp_path, OLDER)
    make_run(tmp_path, NEWER, plot=False)
    panel = MissionHistoryPanel(tmp_path)
    panel.table.selectRow(1)                    # OLDER
    assert panel.detail.section_titles == ["Mission", "Kết thúc", "Độ chính xác", "Thư mục"]
    text = panel.detail.toPlainText()
    assert f"Mã chạy: {OLDER}" in text and "Lý do dừng:" in text and "STM32 xác nhận STOP:" in text
    panel.table.selectRow(0)                    # NEWER: no plot
    assert "Hình" in panel.detail.section_titles and "Không có hình." in panel.detail.toPlainText()
    panel.table.clearSelection()
    assert panel.detail.section_titles == [] and "Chọn một mission" in panel.detail.toPlainText()


def test_double_clicking_the_plot_opens_it_in_a_resizable_window(qapp, tmp_path):
    make_run(tmp_path, OLDER)
    make_run(tmp_path, NEWER, plot=False)
    panel = MissionHistoryPanel(tmp_path)
    panel.table.selectRow(0)                    # no plot: nothing to open
    assert panel.plot.open_large() is None
    panel.table.selectRow(1)
    window = panel.plot.open_large()
    assert window is not None and window.findChild(type(panel.plot)).has_plot
    assert window.width() >= 800 and OLDER in window.windowTitle()
    window.close()


def test_refresh_adds_a_new_mission_on_top_and_keeps_the_selection(qapp, tmp_path):
    make_run(tmp_path, OLDER)
    panel = MissionHistoryPanel(tmp_path)
    panel.table.selectRow(0)
    make_run(tmp_path, NEWER)
    assert [r.run_id for r in panel.refresh()] == [NEWER]
    assert panel.table.rowCount() == 2 and panel.table.item(0, 0).text()
    assert panel.selected_run_id() == OLDER
    assert panel.refresh() == []


# ---- in the dashboard ------------------------------------------------------------------------

@pytest.fixture
def window(qapp, tmp_path):
    """A dashboard whose `mission_reports/` is an empty folder in tmp_path, not the real one."""
    shutil.copytree(Path(__file__).resolve().parents[2] / "config", tmp_path / "config")
    app = RobotApp(tmp_path / "config")
    assert app.mission_report_dir == tmp_path / "mission_reports"
    yield app
    app.close()


def test_the_panel_is_below_the_three_columns_and_off_screen_until_scrolled_to(window):
    panel = window.mission_history
    assert isinstance(panel, MissionHistoryPanel)
    scroll = window.page_scroll
    window.resize(1500, 900)
    window.show()
    QtWidgets.QApplication.processEvents()
    assert scroll.top.isAncestorOf(window.camera_view) and not scroll.top.isAncestorOf(panel)
    assert scroll.widget().isAncestorOf(panel)
    bar = scroll.verticalScrollBar()
    assert bar.value() == 0 and bar.maximum() > 0                  # there is something to scroll to
    assert panel.mapTo(scroll.viewport(), panel.rect().topLeft()).y() >= scroll.viewport().height()
    bar.setValue(bar.maximum())
    QtWidgets.QApplication.processEvents()
    assert panel.mapTo(scroll.viewport(), panel.rect().bottomLeft()).y() <= scroll.viewport().height() + 1
    assert panel.history.root == window.mission_report_dir


def test_a_report_folder_appears_without_any_pi_link(window, tmp_path):
    """The table reads the disk: a dropped link or the command-line tool must not hide a run."""
    assert not window._pi_connected and not window.mission_report_timer.isActive()
    assert window.mission_history_timer.isActive()
    make_run(window.mission_report_dir, NEWER)
    window.mission_history_timer.timeout.emit()            # what the 1.5 s timer does
    assert window.mission_history.table.rowCount() == 1
    assert window.mission_history.records[0].run_id == NEWER


def test_a_saved_report_appears_in_the_table_and_the_status_bar(window, tmp_path):
    make_run(window.mission_report_dir, OLDER, state="STOPPED", reason="turning_wrong_way")
    window._on_mission_reports_finished("mission-reports", "pi", SyncResult((OLDER,), {}), None)
    assert window.mission_history.table.rowCount() == 1
    text = window.status_label.text()
    assert "Lỗi" in text and "Bộ bám đường" in text and OLDER in text


def test_a_failed_sync_changes_nothing(window, tmp_path):
    make_run(window.mission_report_dir, OLDER)
    before = window.status_label.text()
    window._on_mission_reports_finished("mission-reports", "pi", None, object())
    assert window.mission_history.table.rowCount() == 0 and window.status_label.text() == before

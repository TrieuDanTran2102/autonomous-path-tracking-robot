"""MISSION HISTORY panel: one row per finished mission, the plot of the selected run beside it."""

from __future__ import annotations

from pathlib import Path

from PySide6 import QtCore, QtGui, QtSvg, QtWidgets

from autonomous_robot_pc.monitoring.mission_history import (
    MissionHistory,
    MissionRecord,
)

COLUMNS = (
    "Giờ", "Thời lượng", "Trạng thái", "Nguồn lỗi", "Waypoint", "Sai số cuối",
    "CTE tb / max", "Hausdorff", "Góc lệch max", "Quay", "Pose", "Đường thay thế",
)
LEVEL_COLORS = {"ok": "#2ecc71", "info": "#f5c518", "error": "#e5484d", "unknown": "#8b98a8"}
NO_VALUE = "—"
PANEL_MIN_HEIGHT = 300     # full-width strip under the three dashboard columns


def _cm(value: float | None) -> str:
    return NO_VALUE if value is None else f"{value * 100:.1f} cm"


def cells(record: MissionRecord) -> list[str]:
    """The text of one table row, in COLUMNS order."""
    outcome = record.outcome
    cte = (NO_VALUE if record.cte_mean_m is None or record.cte_max_m is None
           else f"{record.cte_mean_m * 100:.1f} / {record.cte_max_m * 100:.1f} cm")
    return [
        record.started_at.strftime("%d/%m %H:%M:%S") if record.started_at else NO_VALUE,
        NO_VALUE if record.duration_s is None else f"{record.duration_s:.1f} s",
        ("⚠ " if outcome.warning or record.problems else "") + outcome.label,
        outcome.source or NO_VALUE,
        f"{record.waypoints_reached}/{record.waypoint_count}",
        _cm(record.end_error_m),
        cte,
        _cm(record.hausdorff_m),
        NO_VALUE if record.max_heading_error_deg is None else f"{record.max_heading_error_deg:.0f}°",
        NO_VALUE if record.turns is None else str(record.turns),
        record.pose_source or NO_VALUE,
        NO_VALUE,       # reserved: the avoidance path (Pi planner) does not exist yet
    ]


Section = tuple[str, list[tuple[str, str]]]


def detail_sections(record: MissionRecord) -> list[Section]:
    """The selected mission as titled compartments of (label, value); a section may have no label."""
    outcome = record.outcome
    row = dict(zip(COLUMNS, cells(record)))
    confirmed = {True: "có", False: "không", None: NO_VALUE}[record.stop_confirmed]
    sections: list[Section] = [
        ("Mission", [
            ("Mã chạy", record.run_id),
            ("Bắt đầu", row["Giờ"]),
            ("Thời lượng", row["Thời lượng"]),
            ("Waypoint", row["Waypoint"]),
            ("Nguồn pose", row["Pose"]),
        ]),
        ("Kết thúc", [
            ("Trạng thái", outcome.label),
            ("Lý do dừng", record.reason or NO_VALUE),
            ("Nguồn lỗi", outcome.source or NO_VALUE),
            ("STM32 xác nhận STOP", confirmed),
        ]),
        ("Độ chính xác", [
            ("Sai số cuối", row["Sai số cuối"]),
            ("CTE tb / max", row["CTE tb / max"]),
            ("Hausdorff", row["Hausdorff"]),
            ("Góc lệch max", row["Góc lệch max"]),
            ("Số lần quay", row["Quay"]),
            ("Vệt / đường đặt",
             NO_VALUE if record.length_ratio is None else f"{record.length_ratio:.2f}"),
        ]),
    ]
    warnings = ([outcome.warning] if outcome.warning else []) + list(record.problems)
    if warnings:
        sections.append(("Cảnh báo", [("", f"⚠ {text}") for text in warnings]))
    if not record.plot_path:
        sections.append(("Hình", [("", "Không có hình.")]))
    sections.append(("Thư mục", [("", str(record.folder))]))
    return sections


def sections_text(sections: list[Section]) -> str:
    lines: list[str] = []
    for title, rows in sections:
        lines.append(title)
        lines += [f"{label}: {value}" if label else value for label, value in rows]
    return "\n".join(lines)


def _breakable(text: str) -> str:
    """A label wraps only at spaces: let long ids and paths also break after _ \\ /."""
    for mark in "_\\/":
        text = text.replace(mark, mark + "\u200b")
    return text


class DetailView(QtWidgets.QScrollArea):
    """The selected mission as stacked compartments, each with a title and label/value rows."""

    CARD_STYLE = (
        "QFrame#detailCard { background: #161d26; border: 1px solid #2a3542; border-radius: 6px; }"
        "QLabel#detailTitle { color: #8b98a8; font-weight: 700; letter-spacing: 1px; }"
        "QLabel#detailKey { color: #8b98a8; }"
    )

    def __init__(self) -> None:
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QtWidgets.QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(QtCore.Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._body = QtWidgets.QWidget()
        self._body.setStyleSheet(self.CARD_STYLE)
        self._column = QtWidgets.QGridLayout(self._body)     # compartments, two per row
        self._column.setContentsMargins(0, 0, 4, 0)
        self._column.setSpacing(8)
        self._column.setColumnStretch(0, 1)
        self._column.setColumnStretch(1, 1)
        self.setWidget(self._body)
        self._text = ""
        self._cards: list[QtWidgets.QFrame] = []
        self._rows = 0

    def toPlainText(self) -> str:  # noqa: N802  (same name as the text widget it replaced)
        return self._text

    @property
    def section_titles(self) -> list[str]:
        return [card.findChild(QtWidgets.QLabel, "detailTitle").text() for card in self._cards]

    def _clear(self) -> None:
        while self._column.count():
            item = self._column.takeAt(0)
            if item.widget() is not None:
                item.widget().hide()          # deleteLater alone leaves it painted until the event loop runs
                item.widget().deleteLater()
        self._column.setRowStretch(self._rows, 0)
        self._rows = 0
        self._cards = []

    def show_message(self, text: str) -> None:
        self._clear()
        label = QtWidgets.QLabel(text)
        label.setObjectName("muted")
        label.setWordWrap(True)
        label.setAlignment(QtCore.Qt.AlignmentFlag.AlignTop)
        self._column.addWidget(label, 0, 0, 1, 2)
        self._rows = 1
        self._column.setRowStretch(1, 1)
        self._text = text

    def show_record(self, record: MissionRecord) -> None:
        self._clear()
        sections = detail_sections(record)
        for number, (title, rows) in enumerate(sections):
            self._column.addWidget(self._card(title, rows, record), number // 2, number % 2,
                                   QtCore.Qt.AlignmentFlag.AlignTop)
        self._rows = (len(sections) + 1) // 2
        self._column.setRowStretch(self._rows, 1)
        self._text = sections_text(sections)

    def _card(self, title: str, rows: list[tuple[str, str]], record: MissionRecord) -> QtWidgets.QFrame:
        card = QtWidgets.QFrame()
        card.setObjectName("detailCard")
        grid = QtWidgets.QGridLayout(card)
        grid.setContentsMargins(10, 8, 10, 8)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(3)
        heading = QtWidgets.QLabel(title)
        heading.setObjectName("detailTitle")
        grid.addWidget(heading, 0, 0, 1, 2)
        for number, (label, value) in enumerate(rows, start=1):
            text = QtWidgets.QLabel(_breakable(value))
            text.setWordWrap(True)
            text.setTextInteractionFlags(QtCore.Qt.TextInteractionFlag.TextSelectableByMouse)
            if label == "Trạng thái":
                text.setStyleSheet(
                    f"color: {LEVEL_COLORS[record.outcome.level]}; font-weight: 700;")
            if label:
                key = QtWidgets.QLabel(label)
                key.setObjectName("detailKey")
                grid.addWidget(key, number, 0, QtCore.Qt.AlignmentFlag.AlignTop)
                grid.addWidget(text, number, 1)
            else:
                grid.addWidget(text, number, 0, 1, 2)
        grid.setColumnStretch(1, 1)
        self._cards.append(card)
        return card


class PlotView(QtWidgets.QWidget):
    """Shows the run's SVG plot on white, as large as fits. The SVG itself is drawn for white."""

    def __init__(self) -> None:
        super().__init__()
        self._renderer = QtSvg.QSvgRenderer(self)
        self._path: Path | None = None
        self._window: QtWidgets.QDialog | None = None
        self.setMinimumSize(200, 200)
        self.setToolTip("Bấm đúp để mở ảnh trong cửa sổ lớn")

    @property
    def has_plot(self) -> bool:
        return self._renderer.isValid()

    def load(self, path: Path | None) -> None:
        if path is None or not self._renderer.load(str(path)):
            self._renderer.load(QtCore.QByteArray())
            path = None
        self._path = path
        self.update()

    def mouseDoubleClickEvent(self, event: QtGui.QMouseEvent) -> None:  # noqa: N802
        self.open_large()

    def open_large(self) -> QtWidgets.QDialog | None:
        """The plot is drawn for the whole run area, so it is small in a narrow panel: show it in
        a window the operator can resize to the screen. Returns the window (None: nothing to show)."""
        if self._path is None:
            return None
        window = QtWidgets.QDialog(self)
        window.setWindowTitle(self._path.stem)
        window.resize(900, 900)
        box = QtWidgets.QVBoxLayout(window)
        box.setContentsMargins(0, 0, 0, 0)
        big = PlotView()
        big.setToolTip("")
        big.load(self._path)
        box.addWidget(big)
        window.setAttribute(QtCore.Qt.WidgetAttribute.WA_DeleteOnClose)
        window.show()
        self._window = window
        return window

    def paintEvent(self, event: QtGui.QPaintEvent) -> None:  # noqa: N802
        painter = QtGui.QPainter(self)
        painter.fillRect(self.rect(), QtGui.QColor("white"))
        if self.has_plot:
            size = self._renderer.defaultSize()
            scale = min(self.width() / max(size.width(), 1), self.height() / max(size.height(), 1))
            width, height = size.width() * scale, size.height() * scale
            painter.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            self._renderer.render(painter, QtCore.QRectF(
                (self.width() - width) / 2, (self.height() - height) / 2, width, height))
        painter.end()


class MissionHistoryPanel(QtWidgets.QFrame):
    """Reads `root` (the PC's `mission_reports/`), newest mission first."""

    def __init__(self, root: Path) -> None:
        super().__init__()
        self.setObjectName("panel")
        self.history = MissionHistory(root)
        self._shown: list[MissionRecord] = []

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        self.title = QtWidgets.QLabel()
        self.title.setObjectName("sectionTitle")
        layout.addWidget(self.title)
        self.empty_label = QtWidgets.QLabel(
            "Chưa có mission nào. Báo cáo hiện ở đây sau khi Pi chạy xong một mission.")
        self.empty_label.setObjectName("muted")
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)

        split = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)   # table | plot | detail
        split.setChildrenCollapsible(False)
        self.table = QtWidgets.QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.setEditTriggers(QtWidgets.QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QtWidgets.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.setWordWrap(False)
        self.table.setMinimumWidth(320)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.itemSelectionChanged.connect(self._show_selected)
        split.addWidget(self.table)

        self.plot = PlotView()
        split.addWidget(self.plot)
        self.detail = DetailView()
        self.detail.setMinimumWidth(300)
        split.addWidget(self.detail)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 2)
        split.setStretchFactor(2, 1)
        split.setSizes([600, 380, 490])
        layout.addWidget(split, 1)

        self.setMinimumHeight(PANEL_MIN_HEIGHT)
        self.refresh()

    @property
    def records(self) -> list[MissionRecord]:
        """The records in the order of the table rows."""
        return list(self._shown)

    def refresh(self) -> list[MissionRecord]:
        """Pick up report folders that appeared since the last call; return the new records."""
        new = self.history.refresh()
        if new or not self._shown:
            self._fill()
        return new

    def _fill(self) -> None:
        selected = self.selected_run_id()
        self._shown = self.history.records()
        self.table.setRowCount(len(self._shown))
        for row, record in enumerate(self._shown):
            for column, text in enumerate(cells(record)):
                item = QtWidgets.QTableWidgetItem(text)
                if column == 2:        # status: colour and text together, never colour alone
                    item.setForeground(QtGui.QBrush(QtGui.QColor(LEVEL_COLORS[record.outcome.level])))
                    font = item.font()
                    font.setBold(True)
                    item.setFont(font)
                    warnings = ([record.outcome.warning] if record.outcome.warning else []) \
                        + list(record.problems)
                    item.setToolTip("\n".join(warnings) or record.reason or "")
                elif column == 3:
                    item.setToolTip(record.reason or "")
                self.table.setItem(row, column, item)
        self.table.resizeColumnsToContents()
        self.title.setText(f"MISSION HISTORY  /  {len(self._shown)} mission  /  "
                           f"{self.history.root}")
        self.empty_label.setVisible(not self._shown)
        self.table.setVisible(bool(self._shown))
        rows = [r.run_id for r in self._shown]
        if selected in rows:
            self.table.selectRow(rows.index(selected))
        else:
            self._show_selected()

    def selected_run_id(self) -> str | None:
        rows = self.table.selectionModel().selectedRows() if self.table.selectionModel() else []
        return self._shown[rows[0].row()].run_id if rows and rows[0].row() < len(self._shown) else None

    def _show_selected(self) -> None:
        run_id = self.selected_run_id()
        record = next((r for r in self._shown if r.run_id == run_id), None)
        if record is None:
            self.plot.load(None)
            self.detail.show_message("Chọn một mission để xem hình đường đặt và đường xe đi.")
            return
        self.plot.load(record.plot_path)
        self.detail.show_record(record)

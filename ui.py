import calendar
import os
from datetime import datetime

from PyQt5.QtCore import Qt, QPropertyAnimation, QEasingCurve, QThread, pyqtSignal, QTimer
from PyQt5.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from main import (
    export_to_ics,
    load_config,
    load_shifts,
    normalize_time,
    parse_shift_time,
    recognize_schedule,
    save_config,
    save_shifts,
)


def format_time_range(start: str, end: str) -> str:
    if start and end:
        return f"{start}-{end}"
    if start:
        return start
    return "待填"


def calc_hours(start: str, end: str) -> float:
    start = normalize_time(start)
    end = normalize_time(end)
    if not start or not end:
        return 0.0
    try:
        t1 = datetime.strptime(start, "%H:%M")
        t2 = datetime.strptime(end, "%H:%M")
        diff = (t2 - t1).total_seconds() / 3600.0
        if diff <= 0:
            diff += 24.0
        return diff
    except ValueError:
        return 0.0


def calc_total_hours(events_map: dict) -> float:
    return sum(
        (
            calc_hours(ev.get("start", ""), ev.get("end", ""))
            for ev in events_map.values()
            if ev.get("enabled")
        ),
        0.0,
    )


class OcrWorker(QThread):
    finished_ok = pyqtSignal(list)
    failed = pyqtSignal(str)

    def __init__(self, image_path: str, target_name: str, year: int, month: int, api_key: str):
        super().__init__()
        self.image_path = image_path
        self.target_name = target_name
        self.year = year
        self.month = month
        self.api_key = api_key

    def run(self):
        try:
            rows = recognize_schedule(
                self.image_path,
                self.target_name,
                hint_year=self.year,
                hint_month=self.month,
                api_key=self.api_key,
            )
            self.finished_ok.emit(rows)
        except Exception as e:
            self.failed.emit(str(e))


class ApiConfigDialog(QDialog):
    def __init__(self, current_key: str = "", current_name: str = "", first_run: bool = False, parent=None):
        super().__init__(parent)
        self.setWindowTitle("首次設定 Gemini API" if first_run else "API 設定")
        self.setFixedSize(410, 250)
        self.setStyleSheet("""
            QDialog {
                background-color: #161618;
                color: #F5F5F7;
                font-family: "Microsoft JhengHei UI", "Segoe UI", sans-serif;
            }
            QLabel { color: #F5F5F7; font-size: 13px; }
            QLabel#hint { color: #AEAEB2; font-size: 12px; }
            QLineEdit {
                background-color: #242426;
                color: #FFFFFF;
                border: 1px solid #3A3A3C;
                border-radius: 10px;
                padding: 7px 10px;
                font-size: 13px;
            }
            QLineEdit:focus { border: 1px solid #0A84FF; }
            QPushButton {
                background-color: #0A84FF;
                color: #FFFFFF;
                border-radius: 12px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #3399FF; }
            QPushButton#cancel { background-color: #2C2C2E; color: #D1D1D6; }
            QPushButton#cancel:hover { background-color: #3A3A3C; }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        hint_text = (
            "請貼上 Google AI Studio 申請的 Gemini API Key。\n"
            "儲存後會自動記住，之後打開程式不用再填。"
        )
        lbl_hint = QLabel(hint_text)
        lbl_hint.setObjectName("hint")
        lbl_hint.setWordWrap(True)
        layout.addWidget(lbl_hint)

        link = QLabel('<a href="https://aistudio.google.com/apikey" style="color:#64B5FF;">點此開啟 Google AI Studio 取得免費 API Key</a>')
        link.setOpenExternalLinks(True)
        layout.addWidget(link)

        row_key = QHBoxLayout()
        row_key.addWidget(QLabel("API Key："))
        self.in_key = QLineEdit(current_key)
        self.in_key.setPlaceholderText("例如 AIzaSy...")
        self.in_key.setEchoMode(QLineEdit.Password)
        row_key.addWidget(self.in_key)
        layout.addLayout(row_key)

        row_name = QHBoxLayout()
        row_name.addWidget(QLabel("預設人名："))
        self.in_name = QLineEdit(current_name)
        self.in_name.setPlaceholderText("選填，可留空")
        row_name.addWidget(self.in_name)
        layout.addLayout(row_name)

        self.chk_show = QCheckBox("顯示 API Key")
        self.chk_show.setStyleSheet("color: #AEAEB2; font-size: 12px;")
        self.chk_show.toggled.connect(
            lambda checked: self.in_key.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )
        layout.addWidget(self.chk_show)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("稍後再填" if first_run else "取消")
        btn_cancel.setObjectName("cancel")
        btn_cancel.setAutoDefault(False)
        btn_cancel.setDefault(False)
        btn_cancel.clicked.connect(self.reject)

        btn_ok = QPushButton("儲存並開始" if first_run else "儲存")
        btn_ok.setDefault(True)
        btn_ok.setAutoDefault(True)
        btn_ok.clicked.connect(self._on_save)

        btn_row.addStretch()
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def _on_save(self):
        if not self.in_key.text().strip():
            QMessageBox.warning(self, "尚未填入 Key", "請先貼上 Gemini API Key。")
            return
        self.accept()

    def get_values(self):
        return self.in_key.text().strip(), self.in_name.text().strip()


class ShiftSettingsDialog(QDialog):
    def __init__(self, shifts_dict: dict, missing_codes=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("班別設定")
        self.resize(440, 420)
        self.setStyleSheet("""
            QDialog {
                background-color: #161618;
                color: #F5F5F7;
                font-family: "Microsoft JhengHei UI", "Segoe UI", sans-serif;
            }
            QLabel { color: #AEAEB2; font-size: 12px; }
            QTableWidget {
                background-color: #242426;
                color: #FFFFFF;
                gridline-color: #3A3A3C;
                border: 1px solid #3A3A3C;
                border-radius: 10px;
                font-size: 13px;
            }
            QTableWidget QLineEdit {
                background-color: #1C1C1E;
                color: #FFFFFF;
                border: 1px solid #0A84FF;
                padding: 0px 4px;
                margin: 0px;
                font-size: 13px;
            }
            QHeaderView::section {
                background-color: #2C2C2E;
                color: #F5F5F7;
                padding: 6px;
                border: none;
                font-weight: bold;
            }
            QTableWidget::item:selected {
                background-color: rgba(10, 132, 255, 0.35);
                color: #FFFFFF;
            }
            QPushButton {
                background-color: #0A84FF;
                color: #FFFFFF;
                border-radius: 12px;
                padding: 7px 14px;
                font-size: 13px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #3399FF; }
            QPushButton#secondary { background-color: #2C2C2E; color: #F5F5F7; }
            QPushButton#secondary:hover { background-color: #3A3A3C; }
            QPushButton#danger { background-color: rgba(255, 69, 58, 0.22); color: #FF6961; border: 1px solid rgba(255, 69, 58, 0.45); }
            QPushButton#danger:hover { background-color: rgba(255, 69, 58, 0.35); }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        tip = QLabel("雙擊儲存格即可修改（24 小時制免冒號，例如 1500、2130、2300）")
        layout.addWidget(tip)

        self.table = QTableWidget(0, 3)
        self.table.setHorizontalHeaderLabels(["代號", "上班時間", "下班時間"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        layout.addWidget(self.table, 1)

        for code, times in shifts_dict.items():
            s = times[0].replace(":", "") if len(times) > 0 else ""
            e = times[1].replace(":", "") if len(times) > 1 else ""
            self._append_row(code, s, e)

        for code in sorted(set(missing_codes or [])):
            if code and code not in shifts_dict:
                self._append_row(code, "", "")

        edit_row = QHBoxLayout()
        btn_add = QPushButton("＋ 新增列")
        btn_add.setObjectName("secondary")
        btn_add.setAutoDefault(False)
        btn_add.setDefault(False)
        btn_add.clicked.connect(lambda: self._append_row("", "", ""))
        btn_del = QPushButton("刪除選取")
        btn_del.setObjectName("danger")
        btn_del.setAutoDefault(False)
        btn_del.setDefault(False)
        btn_del.clicked.connect(self._delete_selected)
        edit_row.addWidget(btn_add)
        edit_row.addWidget(btn_del)
        edit_row.addStretch()
        layout.addLayout(edit_row)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("取消")
        btn_cancel.setObjectName("secondary")
        btn_cancel.setAutoDefault(False)
        btn_cancel.setDefault(False)
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("儲存並套用")
        btn_save.setDefault(True)
        btn_save.setAutoDefault(True)
        btn_save.clicked.connect(self.accept)
        btn_row.addStretch()
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _append_row(self, code: str, start: str, end: str):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(code))
        self.table.setItem(row, 1, QTableWidgetItem(start))
        self.table.setItem(row, 2, QTableWidgetItem(end))

    def _delete_selected(self):
        rows = sorted({idx.row() for idx in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)

    def get_shifts(self) -> dict:
        result = {}
        for r in range(self.table.rowCount()):
            c_item = self.table.item(r, 0)
            s_item = self.table.item(r, 1)
            e_item = self.table.item(r, 2)
            code = c_item.text().strip() if c_item else ""
            start = normalize_time(s_item.text()) if s_item else ""
            end = normalize_time(e_item.text()) if e_item else ""
            if code and start and end:
                result[code] = [start, end]
        return result


class PreOcrDialog(QDialog):
    def __init__(self, filename: str, default_name: str, default_title: str, year: int, month: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("辨識設定")
        self.setFixedSize(330, 260)
        self.setStyleSheet("""
            QDialog {
                background-color: #161618;
                color: #F5F5F7;
                font-family: "Microsoft JhengHei UI", "Segoe UI", sans-serif;
            }
            QLabel { color: #F5F5F7; font-size: 13px; }
            QLineEdit, QSpinBox {
                background-color: #242426;
                color: #FFFFFF;
                border: 1px solid #3A3A3C;
                border-radius: 10px;
                padding: 6px 10px;
                font-size: 13px;
            }
            QLineEdit:focus, QSpinBox:focus { border: 1px solid #0A84FF; }
            QPushButton {
                background-color: #0A84FF;
                color: #FFFFFF;
                border-radius: 12px;
                padding: 8px 16px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #3399FF; }
            QPushButton#cancel { background-color: #2C2C2E; color: #D1D1D6; }
            QPushButton#cancel:hover { background-color: #3A3A3C; }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        lbl_file = QLabel(f"圖片：{filename}")
        lbl_file.setStyleSheet("color: #64B5FF; font-weight: bold;")
        layout.addWidget(lbl_file)

        row_name = QHBoxLayout()
        row_name.addWidget(QLabel("人名："))
        self.in_name = QLineEdit(default_name)
        self.in_name.setPlaceholderText("請輸入班表上的姓名")
        row_name.addWidget(self.in_name)
        layout.addLayout(row_name)

        row_title = QHBoxLayout()
        row_title.addWidget(QLabel("行程名稱："))
        self.in_title = QLineEdit(default_title)
        self.in_title.setPlaceholderText("預設為「班」")
        row_title.addWidget(self.in_title)
        layout.addLayout(row_title)

        row_ym = QHBoxLayout()
        row_ym.addWidget(QLabel("參考年月："))
        self.in_year = QSpinBox()
        self.in_year.setRange(2020, 2035)
        self.in_year.setValue(year)
        self.in_month = QSpinBox()
        self.in_month.setRange(1, 12)
        self.in_month.setValue(month)
        row_ym.addWidget(self.in_year)
        row_ym.addWidget(QLabel("年"))
        row_ym.addWidget(self.in_month)
        row_ym.addWidget(QLabel("月"))
        layout.addLayout(row_ym)

        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("取消")
        btn_cancel.setObjectName("cancel")
        btn_cancel.setAutoDefault(False)
        btn_cancel.setDefault(False)
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("開始辨識")
        btn_ok.setDefault(True)
        btn_ok.setAutoDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def get_values(self):
        return (
            self.in_name.text().strip(),
            self.in_title.text().strip() or "班",
            self.in_year.value(),
            self.in_month.value(),
        )


class EditShiftDialog(QDialog):
    def __init__(self, date_str, code, start, end, enabled, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"編輯 {date_str}")
        self.setFixedSize(310, 235)
        self.setStyleSheet("""
            QDialog {
                background-color: #161618;
                color: #F5F5F7;
                font-family: "Microsoft JhengHei UI", "Segoe UI", sans-serif;
            }
            QLabel { color: #F5F5F7; font-size: 14px; }
            QLineEdit {
                background-color: #242426;
                color: #FFFFFF;
                border: 1px solid #3A3A3C;
                border-radius: 10px;
                padding: 7px 10px;
                font-size: 14px;
            }
            QLineEdit:focus { border: 1px solid #0A84FF; }
            QCheckBox { color: #F5F5F7; font-size: 14px; spacing: 8px; }
            QPushButton {
                background-color: #FF453A;
                color: #FFFFFF;
                border-radius: 12px;
                padding: 8px 16px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover { background-color: #FF6961; }
            QPushButton#cancel { background-color: #2C2C2E; color: #D1D1D6; }
            QPushButton#cancel:hover { background-color: #3A3A3C; }
        """)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.chk_enabled = QCheckBox("匯出此筆班表到 .ics")
        self.chk_enabled.setChecked(enabled)
        layout.addWidget(self.chk_enabled)

        row_code = QHBoxLayout()
        row_code.addWidget(QLabel("原代號："))
        self.in_code = QLineEdit(code)
        row_code.addWidget(self.in_code)
        layout.addLayout(row_code)

        row_start = QHBoxLayout()
        row_start.addWidget(QLabel("上班時間："))
        self.in_start = QLineEdit(start.replace(":", ""))
        self.in_start.setPlaceholderText("例如 1500")
        row_start.addWidget(self.in_start)
        layout.addLayout(row_start)

        row_end = QHBoxLayout()
        row_end.addWidget(QLabel("下班時間："))
        self.in_end = QLineEdit(end.replace(":", ""))
        self.in_end.setPlaceholderText("例如 2300")
        row_end.addWidget(self.in_end)
        layout.addLayout(row_end)

        btn_row = QHBoxLayout()
        btn_cancel = QPushButton("取消")
        btn_cancel.setObjectName("cancel")
        btn_cancel.setAutoDefault(False)
        btn_cancel.setDefault(False)
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("儲存")
        btn_ok.setDefault(True)
        btn_ok.setAutoDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        layout.addLayout(btn_row)

    def get_values(self):
        return (
            self.chk_enabled.isChecked(),
            self.in_code.text().strip(),
            normalize_time(self.in_start.text()),
            normalize_time(self.in_end.text()),
        )


class DayCell(QFrame):
    def __init__(
        self,
        day_num,
        date_str,
        shift_data=None,
        event_title="班",
        is_today=False,
        is_weekend=False,
        on_edit=None,
        on_delete=None,
    ):
        super().__init__()
        self.date_str = date_str
        self.shift_data = shift_data
        self.on_edit = on_edit
        self.on_delete = on_delete

        self.setMinimumHeight(110)
        self.setCursor(Qt.PointingHandCursor)

        if is_weekend:
            self.setStyleSheet("""
                DayCell {
                    background-color: rgba(218, 130, 148, 0.14);
                    border: 1px solid rgba(218, 130, 148, 0.34);
                    border-radius: 12px;
                }
                DayCell:hover {
                    background-color: rgba(218, 130, 148, 0.24);
                    border: 1px solid rgba(218, 130, 148, 0.58);
                }
            """)
        else:
            self.setStyleSheet("""
                DayCell {
                    background-color: rgba(28, 28, 30, 0.55);
                    border: 1px solid rgba(255, 255, 255, 0.14);
                    border-radius: 12px;
                }
                DayCell:hover {
                    background-color: rgba(48, 48, 52, 0.72);
                    border: 1px solid rgba(255, 255, 255, 0.32);
                }
            """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        lbl_day = QLabel(str(day_num))
        lbl_day.setAlignment(Qt.AlignCenter)
        lbl_day.setFixedSize(28, 28)
        if is_today:
            lbl_day.setStyleSheet("""
                background-color: #FF453A;
                color: #FFFFFF;
                border-radius: 14px;
                font-size: 15px;
                font-weight: bold;
            """)
        else:
            lbl_day.setStyleSheet("color: #AEAEB2; font-size: 15px; font-weight: bold;")

        top_row = QHBoxLayout()
        top_row.addWidget(lbl_day)
        top_row.addStretch()
        layout.addLayout(top_row)

        if shift_data is not None:
            enabled = shift_data.get("enabled", False)
            code = shift_data.get("code", "")
            start = shift_data.get("start", "")
            end = shift_data.get("end", "")

            if enabled:
                is_missing_time = not (start and end)
                bg = "rgba(255, 159, 10, 0.24)" if is_missing_time else "rgba(10, 132, 255, 0.26)"
                bar = "#FF9F0A" if is_missing_time else "#0A84FF"
                tag_color = "#FFD08A" if is_missing_time else "#64B5FF"

                badge = QFrame()
                badge.setStyleSheet(f"""
                    QFrame {{
                        background-color: {bg};
                        border-left: 3px solid {bar};
                        border-radius: 6px;
                    }}
                """)
                b_layout = QVBoxLayout(badge)
                b_layout.setContentsMargins(6, 3, 4, 3)
                b_layout.setSpacing(0)

                tag_text = f"{event_title} ({code})" if code else event_title
                lbl_tag = QLabel(tag_text)
                lbl_tag.setStyleSheet(f"color: {tag_color}; font-size: 11px; font-weight: bold; border: none; background: transparent;")
                lbl_time = QLabel(format_time_range(start, end))
                lbl_time.setStyleSheet("color: #FFFFFF; font-size: 12px; font-weight: 600; border: none; background: transparent;")

                b_layout.addWidget(lbl_tag)
                b_layout.addWidget(lbl_time)
                layout.addWidget(badge)
            else:
                badge = QFrame()
                badge.setStyleSheet("""
                    QFrame {
                        background-color: rgba(142, 142, 147, 0.16);
                        border-left: 3px solid #8E8E93;
                        border-radius: 6px;
                    }
                """)
                b_layout = QVBoxLayout(badge)
                b_layout.setContentsMargins(6, 3, 4, 3)
                lbl_off = QLabel(code if code else "休")
                lbl_off.setStyleSheet("color: #AEAEB2; font-size: 11px; border: none; background: transparent;")
                b_layout.addWidget(lbl_off)
                layout.addWidget(badge)

        layout.addStretch()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and self.on_edit:
            self.on_edit(self.date_str)
        elif event.button() == Qt.RightButton:
            menu = QMenu(self)
            menu.setStyleSheet("""
                QMenu {
                    background-color: #242426;
                    color: #F5F5F7;
                    border: 1px solid #3A3A3C;
                    border-radius: 8px;
                    padding: 4px;
                }
                QMenu::item { padding: 6px 18px; border-radius: 6px; }
                QMenu::item:selected { background-color: #0A84FF; color: #FFFFFF; }
                QMenu::item:disabled { color: #6E6E73; }
            """)
            act_edit = menu.addAction("新增 / 修改")
            act_del = menu.addAction("移除此日")
            act_del.setEnabled(self.shift_data is not None)

            chosen = menu.exec_(event.globalPos())
            if chosen == act_edit and self.on_edit:
                self.on_edit(self.date_str)
            elif chosen == act_del and self.on_delete:
                self.on_delete(self.date_str)


class DropZoneFrame(QFrame):
    def __init__(self, on_click=None):
        super().__init__()
        self.on_click = on_click
        self.setObjectName("dropZone")
        self.setMinimumHeight(80)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event):
        if self.on_click:
            self.on_click()


class ShiftApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("排班器")
        self.resize(860, 880)
        self.setAcceptDrops(True)

        cfg = load_config()
        self.api_key = cfg["api_key"]
        self.target_name = cfg["target_name"]
        self.shifts_dict = load_shifts()
        self.image_path = None
        self.event_title = "班"
        self.events_map = {}
        self.ocr_worker = None

        now = datetime.now()
        self.display_year = now.year
        self.display_month = now.month

        self.setStyleSheet("""
            QMainWindow {
                background: qlineargradient(
                    x1:0, y1:0, x2:1, y2:1,
                    stop:0 #0B0B10, stop:0.5 #13111C, stop:1 #090A0F
                );
            }
            QWidget {
                color: #F5F5F7;
                font-family: "Microsoft JhengHei UI", "Segoe UI", sans-serif;
                background: transparent;
            }
            QFrame#glassBar {
                background-color: rgba(28, 28, 30, 0.72);
                border: 1px solid rgba(255, 255, 255, 0.10);
                border-radius: 18px;
            }
            QFrame#dropZone {
                background-color: rgba(10, 132, 255, 0.10);
                border: 1.5px dashed rgba(10, 132, 255, 0.55);
                border-radius: 16px;
            }
            QFrame#dropZone:hover {
                background-color: rgba(10, 132, 255, 0.18);
                border: 1.5px dashed rgba(100, 181, 255, 0.85);
            }
            QPushButton.pill {
                background-color: rgba(44, 44, 46, 0.85);
                color: #FFFFFF;
                border: 1px solid rgba(255, 255, 255, 0.12);
                border-radius: 15px;
                padding: 7px 14px;
                font-size: 13px;
                font-weight: 600;
            }
            QPushButton.pill:hover { background-color: rgba(72, 72, 74, 0.95); }
            QPushButton.pill:disabled {
                background-color: rgba(44, 44, 46, 0.45);
                color: #6E6E73;
                border: 1px solid rgba(255, 255, 255, 0.06);
            }
            QPushButton.primary {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0A84FF, stop:1 #3399FF);
                color: #FFFFFF;
                border: none;
                border-radius: 16px;
                padding: 9px 20px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton.primary:hover {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #3399FF, stop:1 #5EB0FF);
            }
            QPushButton.primary:disabled {
                background: rgba(58, 58, 60, 0.7);
                color: #6E6E73;
            }
        """)

        self.init_ui()
        self.render_calendar()

        if not self.api_key:
            QTimer.singleShot(150, lambda: self.open_api_settings(first_run=True))

    def init_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(18, 18, 18, 18)
        main_layout.setSpacing(12)

        self.drop_zone = DropZoneFrame(on_click=self.pick_image)
        dz_layout = QVBoxLayout(self.drop_zone)
        dz_layout.setContentsMargins(16, 14, 16, 14)
        dz_layout.setSpacing(4)

        dz_title = QLabel("選擇班表圖片")
        dz_title.setAlignment(Qt.AlignCenter)
        dz_title.setStyleSheet("color: #64B5FF; font-size: 15px; font-weight: bold;")

        self.lbl_file = QLabel("或直接拖曳圖片至此區塊（會先詢問人名與年月再辨識）")
        self.lbl_file.setAlignment(Qt.AlignCenter)
        self.lbl_file.setStyleSheet("color: #9BB8D9; font-size: 12px;")

        dz_layout.addWidget(dz_title)
        dz_layout.addWidget(self.lbl_file)
        main_layout.addWidget(self.drop_zone)

        header_row = QHBoxLayout()
        header_left = QVBoxLayout()
        header_left.setSpacing(0)
        self.lbl_year = QLabel(f"{self.display_year}年")
        self.lbl_year.setStyleSheet("color: #FF453A; font-size: 15px; font-weight: bold;")
        self.lbl_month = QLabel(f"{self.display_month}月")
        self.lbl_month.setStyleSheet("color: #FFFFFF; font-size: 36px; font-weight: bold;")
        header_left.addWidget(self.lbl_year)
        header_left.addWidget(self.lbl_month)
        header_row.addLayout(header_left)

        btn_prev = QPushButton("◀")
        btn_prev.setProperty("class", "pill")
        btn_prev.setFixedSize(38, 38)
        btn_prev.clicked.connect(lambda: self.change_month(-1))

        btn_next = QPushButton("▶")
        btn_next.setProperty("class", "pill")
        btn_next.setFixedSize(38, 38)
        btn_next.clicked.connect(lambda: self.change_month(1))

        nav_row = QHBoxLayout()
        nav_row.setSpacing(6)
        nav_row.addWidget(btn_prev)
        nav_row.addWidget(btn_next)
        header_row.addSpacing(14)
        header_row.addLayout(nav_row)
        header_row.addStretch()

        header_right = QVBoxLayout()
        header_right.setSpacing(5)
        self.lbl_total_hours = QLabel("總時數：0 小時")
        self.lbl_total_hours.setAlignment(Qt.AlignCenter)
        self.lbl_total_hours.setStyleSheet("""
            background-color: rgba(10, 132, 255, 0.18);
            color: #9DD1FF;
            border: 1px solid rgba(10, 132, 255, 0.45);
            border-radius: 12px;
            padding: 5px 14px;
            font-size: 14px;
            font-weight: bold;
        """)
        lbl_legend = QLabel("● 藍：上班 ● 橘：缺時間待補 ● 灰：休假/未辨識")
        lbl_legend.setStyleSheet("color: #AEAEB2; font-size: 12px;")
        header_right.addWidget(self.lbl_total_hours, alignment=Qt.AlignRight)
        header_right.addWidget(lbl_legend, alignment=Qt.AlignRight)
        header_row.addLayout(header_right)
        main_layout.addLayout(header_row)

        week_layout = QGridLayout()
        week_layout.setSpacing(6)
        for col, w in enumerate(["日", "一", "二", "三", "四", "五", "六"]):
            lbl = QLabel(w)
            lbl.setAlignment(Qt.AlignCenter)
            color = "#DA8294" if col in (0, 6) else "#AEAEB2"
            lbl.setStyleSheet(f"color: {color}; font-size: 14px; font-weight: bold;")
            week_layout.addWidget(lbl, 0, col)
        main_layout.addLayout(week_layout)

        self.cal_container = QWidget()
        self.cal_grid = QGridLayout(self.cal_container)
        self.cal_grid.setContentsMargins(0, 0, 0, 0)
        self.cal_grid.setSpacing(6)
        main_layout.addWidget(self.cal_container, 1)

        bottom_frame = QFrame()
        bottom_frame.setObjectName("glassBar")
        bottom_bar = QHBoxLayout(bottom_frame)
        bottom_bar.setContentsMargins(14, 10, 14, 10)

        self.lbl_status = QLabel("就緒：請拖曳或點擊選擇班表圖片")
        self.lbl_status.setStyleSheet("color: #AEAEB2; font-size: 13px;")

        self.btn_api = QPushButton("API 設定")
        self.btn_api.setProperty("class", "pill")
        self.btn_api.setMinimumHeight(36)
        self.btn_api.clicked.connect(lambda: self.open_api_settings(first_run=False))

        self.btn_shifts = QPushButton("班別設定")
        self.btn_shifts.setProperty("class", "pill")
        self.btn_shifts.setMinimumHeight(36)
        self.btn_shifts.clicked.connect(self.open_shift_settings)

        self.btn_clear = QPushButton("清空全部")
        self.btn_clear.setProperty("class", "pill")
        self.btn_clear.setMinimumHeight(36)
        self.btn_clear.clicked.connect(self.clear_all)
        self.btn_clear.setEnabled(False)

        self.btn_export = QPushButton("匯出 .ics 檔")
        self.btn_export.setProperty("class", "primary")
        self.btn_export.clicked.connect(self.run_export)
        self.btn_export.setEnabled(False)

        bottom_bar.addWidget(self.lbl_status, 1)
        bottom_bar.addWidget(self.btn_api)
        bottom_bar.addWidget(self.btn_shifts)
        bottom_bar.addWidget(self.btn_clear)
        bottom_bar.addWidget(self.btn_export)
        main_layout.addWidget(bottom_frame)

    def open_api_settings(self, first_run: bool = False) -> bool:
        dlg = ApiConfigDialog(
            current_key=self.api_key,
            current_name=self.target_name,
            first_run=first_run,
            parent=self,
        )
        if dlg.exec_() != QDialog.Accepted:
            return False

        key, name = dlg.get_values()
        self.api_key = key
        self.target_name = name
        save_config(key, name)
        self.lbl_status.setText("已儲存 API 設定，之後啟動可直接使用")
        return True

    def open_shift_settings(self):
        missing_codes = [
            e["code"]
            for e in self.events_map.values()
            if e.get("enabled") and not (e.get("start") and e.get("end")) and e.get("code")
        ]
        dlg = ShiftSettingsDialog(self.shifts_dict, missing_codes=missing_codes, parent=self)
        if dlg.exec_() != QDialog.Accepted:
            return

        self.shifts_dict = dlg.get_shifts()
        save_shifts(self.shifts_dict)

        updated = 0
        for ev in self.events_map.values():
            if not ev.get("enabled"):
                continue
            code = ev.get("code", "")
            if code in self.shifts_dict:
                new_s, new_e = self.shifts_dict[code][0], self.shifts_dict[code][1]
                if ev.get("start") != new_s or ev.get("end") != new_e:
                    ev["start"] = new_s
                    ev["end"] = new_e
                    updated += 1

        self._refresh_buttons()
        self.render_calendar()
        self.lbl_status.setText(f"已儲存班別設定，並自動套用至 {updated} 天")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            path = urls[0].toLocalFile()
            if path.lower().endswith((".png", ".jpg", ".jpeg", ".webp")):
                self.prompt_and_start_ocr(path)

    def pick_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "選擇班表圖片", "", "Images (*.png *.jpg *.jpeg *.webp)"
        )
        if path:
            self.prompt_and_start_ocr(path)

    def prompt_and_start_ocr(self, path: str):
        if not self.api_key:
            if not self.open_api_settings(first_run=True):
                return

        filename = os.path.basename(path)
        dlg = PreOcrDialog(
            filename=filename,
            default_name=self.target_name,
            default_title=self.event_title,
            year=self.display_year,
            month=self.display_month,
            parent=self,
        )
        if dlg.exec_() != QDialog.Accepted:
            return

        name, title, y, m = dlg.get_values()
        self.target_name = name
        self.event_title = title
        self.display_year = y
        self.display_month = m
        self.image_path = path

        save_config(self.api_key, self.target_name)

        self.lbl_file.setText(f"辨識中：{filename}（對象：{name or '單人表'}）")
        self.lbl_status.setText("正在呼叫 Gemini 辨識班表，請稍候...")
        self.drop_zone.setEnabled(False)

        self.ocr_worker = OcrWorker(path, name, y, m, self.api_key)
        self.ocr_worker.finished_ok.connect(self._on_ocr_success)
        self.ocr_worker.failed.connect(self._on_ocr_failed)
        self.ocr_worker.start()

    def _on_ocr_success(self, rows: list):
        self.drop_zone.setEnabled(True)
        self.shifts_dict = load_shifts()
        self.events_map.clear()

        for row in rows:
            date_str = str(row.get("date", "")).strip()
            if not date_str:
                continue
            code = str(row.get("code", "")).strip()
            ai_start = str(row.get("start", "")).strip()
            ai_end = str(row.get("end", "")).strip()
            start, end, is_work = parse_shift_time(code, self.shifts_dict, ai_start, ai_end)
            self.events_map[date_str] = {
                "enabled": is_work,
                "date": date_str,
                "code": code,
                "start": start,
                "end": end,
            }

        if rows and rows[0].get("date"):
            try:
                dt = datetime.strptime(rows[0]["date"], "%Y-%m-%d")
                self.display_year = dt.year
                self.display_month = dt.month
            except ValueError:
                pass

        work_count = sum(1 for e in self.events_map.values() if e["enabled"])
        off_count = len(self.events_map) - work_count
        missing_time = sum(1 for e in self.events_map.values() if e["enabled"] and not (e["start"] and e["end"]))

        self._refresh_buttons()
        self.render_calendar()

        filename = os.path.basename(self.image_path) if self.image_path else ""
        self.lbl_file.setText(f"辨識完成：{filename}（點擊任意格子即可新增或修改）")

        status_msg = f"共辨識 {len(self.events_map)} 天（上班 {work_count}、休假/未辨識 {off_count}）"
        if missing_time:
            status_msg += f"｜⚠️ 有 {missing_time} 天缺時間請點「班別設定」補填"
        self.lbl_status.setText(status_msg)

    def _on_ocr_failed(self, err_msg: str):
        self.drop_zone.setEnabled(True)
        self.lbl_file.setText("辨識失敗，請重試或點擊重新選圖")
        self.lbl_status.setText("辨識失敗")
        QMessageBox.critical(self, "辨識失敗", err_msg)

    def _refresh_buttons(self):
        has_any = bool(self.events_map)
        has_exportable = any(e["enabled"] and e["start"] and e["end"] for e in self.events_map.values())
        self.btn_clear.setEnabled(has_any)
        self.btn_export.setEnabled(has_exportable)

    def animate_calendar_fade(self):
        effect = QGraphicsOpacityEffect(self.cal_container)
        self.cal_container.setGraphicsEffect(effect)
        self.anim = QPropertyAnimation(effect, b"opacity")
        self.anim.setDuration(220)
        self.anim.setStartValue(0.5)
        self.anim.setEndValue(1.0)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)
        self.anim.start()

    def render_calendar(self):
        while self.cal_grid.count():
            item = self.cal_grid.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        self.lbl_year.setText(f"{self.display_year}年")
        self.lbl_month.setText(f"{self.display_month}月")

        total = calc_total_hours(self.events_map)
        formatted = f"{int(total)}" if float(total).is_integer() else f"{total:.1f}"
        self.lbl_total_hours.setText(f"總時數：{formatted} 小時")

        today_str = datetime.now().strftime("%Y-%m-%d")
        cal = calendar.Calendar(firstweekday=6)
        month_days = cal.monthdayscalendar(self.display_year, self.display_month)

        for r, week in enumerate(month_days):
            for c, day in enumerate(week):
                if day == 0:
                    empty = QFrame()
                    empty.setStyleSheet("background-color: transparent;")
                    self.cal_grid.addWidget(empty, r, c)
                else:
                    date_str = f"{self.display_year:04d}-{self.display_month:02d}-{day:02d}"
                    cell = DayCell(
                        day_num=day,
                        date_str=date_str,
                        shift_data=self.events_map.get(date_str),
                        event_title=self.event_title,
                        is_today=(date_str == today_str),
                        is_weekend=(c in (0, 6)),
                        on_edit=self.edit_day,
                        on_delete=self.delete_day,
                    )
                    self.cal_grid.addWidget(cell, r, c)

        self.animate_calendar_fade()

    def edit_day(self, date_str: str):
        ev = self.events_map.get(
            date_str, {"enabled": True, "date": date_str, "code": "", "start": "", "end": ""}
        )
        dlg = EditShiftDialog(date_str, ev["code"], ev["start"], ev["end"], ev["enabled"], parent=self)
        if dlg.exec_() == QDialog.Accepted:
            enabled, code, start, end = dlg.get_values()
            self.events_map[date_str] = {
                "enabled": enabled,
                "date": date_str,
                "code": code,
                "start": start,
                "end": end,
            }
            self._refresh_buttons()
            self.render_calendar()

    def delete_day(self, date_str: str):
        if date_str in self.events_map:
            del self.events_map[date_str]
            self._refresh_buttons()
            self.render_calendar()
            self.lbl_status.setText(f"已移除 {date_str}")

    def change_month(self, delta: int):
        m = self.display_month + delta
        y = self.display_year
        if m < 1:
            m = 12
            y -= 1
        elif m > 12:
            m = 1
            y += 1
        self.display_year = y
        self.display_month = m
        self.render_calendar()

    def clear_all(self):
        self.events_map.clear()
        self.image_path = None
        self.lbl_file.setText("或直接拖曳圖片至此區塊（會先詢問人名與年月再辨識）")
        self._refresh_buttons()
        self.render_calendar()
        self.lbl_status.setText("已清空")

    def run_export(self):
        events = list(self.events_map.values())
        missing = [e["date"] for e in events if e["enabled"] and not (e["start"] and e["end"])]
        if missing:
            reply = QMessageBox.question(
                self,
                "仍有缺時間的日期",
                f"以下日期缺少上下班時間，匯出時會被略過：\n{', '.join(missing[:10])}\n\n確定仍要匯出嗎？",
                QMessageBox.Yes | QMessageBox.No,
            )
            if reply != QMessageBox.Yes:
                return

        default_name = f"班表_{self.display_year}_{self.display_month:02d}.ics"
        out_path, _ = QFileDialog.getSaveFileName(
            self, "儲存 .ics 行事曆檔案", default_name, "iCalendar (*.ics)"
        )
        if not out_path:
            return

        try:
            count = export_to_ics(events, out_path, title=self.event_title)
            self.lbl_status.setText(f"已匯出 {count} 筆行程至 {os.path.basename(out_path)}")
            QMessageBox.information(
                self,
                "匯出完成",
                f"成功匯出 {count} 筆「{self.event_title}」行程！\n\n檔案位置：{out_path}",
            )
        except Exception as e:
            QMessageBox.critical(self, "匯出失敗", str(e))
            self.lbl_status.setText("匯出失敗")
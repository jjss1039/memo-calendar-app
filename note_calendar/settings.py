"""로컬 백업과 복원을 관리하는 설정 대화상자."""

from datetime import datetime
from pathlib import Path
import sqlite3
from zipfile import BadZipFile

from PySide6.QtCore import Qt, QUrl, QSignalBlocker
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel, QMessageBox,
    QPushButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
)

from .backup import BackupError


ERRORS = (BackupError, OSError, sqlite3.Error, BadZipFile, ValueError)
FILTER = "노트캘린더 백업 (*.ncb)"


def settings_icon():
    image = QPixmap(48, 48)
    image.fill(Qt.transparent)
    image.setDevicePixelRatio(2)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.translate(12, 12)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#52645f"))
    for _ in range(8):
        painter.drawRoundedRect(-2, -11, 4, 6, 1, 1)
        painter.rotate(45)
    painter.drawEllipse(-8, -8, 16, 16)
    painter.setCompositionMode(QPainter.CompositionMode_Clear)
    painter.drawEllipse(-4, -4, 8, 8)
    painter.end()
    return QIcon(image)


def label(text, name):
    item = QLabel(text)
    item.setObjectName(name)
    return item


def stamp(value):
    return datetime.fromisoformat(value).astimezone().strftime("%Y-%m-%d %H:%M:%S")


class SettingsDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.owner = window
        self.backups = window.backups
        self.setWindowTitle("설정")
        self.setObjectName("Settings")
        self.resize(555, 525)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)
        layout.addWidget(label("데이터 관리", "PageTitle"))
        self.save_button = self.action(layout, "데이터 백업", "모든 메모와 일정을 백업 파일로 저장합니다.",
                                       "지금 백업하기", self.backup)
        self.restore_button = self.action(layout, "데이터 복원", "백업 파일에서 데이터를 복원합니다.",
                                          "파일 선택하기", self.restore)
        footer = QHBoxLayout()
        self.last = label("", "Muted")
        footer.addWidget(self.last, 1)
        folder = QPushButton("백업 폴더 열기")
        folder.clicked.connect(self.open_folder)
        footer.addWidget(folder)
        layout.addLayout(footer)
        self.auto = QCheckBox("자동 백업 사용")
        self.auto.toggled.connect(self.toggle)
        layout.addWidget(self.auto)
        layout.addWidget(label("변경 사항이 있을 때 정상 종료 시 백업합니다. 최근 10개를 보관합니다.", "Muted"))
        layout.addWidget(label("백업 이력", "SectionTitle"))
        self.listing = QTreeWidget()
        self.listing.setObjectName("TrashList")
        self.listing.setHeaderLabels(["백업 날짜 및 시간", "종류", "파일 크기"])
        self.listing.setRootIsDecorated(False)
        self.listing.setMinimumHeight(110)
        self.listing.header().setStretchLastSection(False)
        self.listing.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.listing.setColumnWidth(1, 105)
        self.listing.setColumnWidth(2, 120)
        self.listing.itemDoubleClicked.connect(lambda item, _: self.restore_file(item.data(0, Qt.UserRole)))
        layout.addWidget(self.listing, 1)
        self.refresh()

    @staticmethod
    def action(layout, title, help_text, caption, handler):
        frame = QFrame()
        frame.setObjectName("DataAction")
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 11, 14, 11)
        info = QVBoxLayout()
        info.addWidget(label(title, "SectionTitle"))
        info.addWidget(label(help_text, "Muted"))
        row.addLayout(info, 1)
        button = QPushButton(caption)
        button.clicked.connect(handler)
        row.addWidget(button)
        layout.addWidget(frame)
        return button

    def refresh(self):
        with QSignalBlocker(self.auto):
            self.auto.setChecked(self.backups.enabled)
        self.listing.clear()
        try:
            history = self.backups.history()
            self.last.setText("마지막 백업  " + (stamp(history[0].created) if history else "아직 없음"))
            for record in history:
                kind = {"manual": "수동", "auto": "자동", "before": "복원 전"}[record.kind]
                size = record.size
                pretty = f"{size / 1024:.1f} KB" if size < 1048576 else f"{size / 1048576:.2f} MB"
                item = QTreeWidgetItem([stamp(record.created), kind, pretty])
                item.setData(0, Qt.UserRole, str(record.path))
                for column in range(3):
                    item.setToolTip(column, f"{record.path}\n{size:,} 바이트 · 더블클릭하여 복원")
                self.listing.addTopLevelItem(item)
        except (*ERRORS, KeyError):
            self.last.setText("백업 이력을 읽지 못했습니다.")

    def toggle(self, enabled):
        try:
            self.backups.set_enabled(enabled)
        except sqlite3.Error as error:
            with QSignalBlocker(self.auto):
                self.auto.setChecked(not enabled)
            QMessageBox.warning(self, "설정 저장 실패", str(error))

    def open_folder(self):
        folder = self.backups.folder
        try:
            folder.mkdir(parents=True, exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder))):
                raise OSError("백업 폴더를 열 수 없습니다.")
        except OSError as error:
            QMessageBox.warning(self, "폴더 열기 실패", str(error))

    def backup(self):
        default = self.backups.folder / f"노트캘린더-{datetime.now():%Y%m%d-%H%M%S}.ncb"
        try:
            default.parent.mkdir(parents=True, exist_ok=True)
            name, _ = QFileDialog.getSaveFileName(self, "데이터 백업", str(default), FILTER)
            if not name:
                return
            path = Path(name)
            if not path.suffix:
                path = path.with_suffix(".ncb")
                if path.exists() and QMessageBox.question(
                        self, "백업 파일 교체", "기존 백업 파일을 교체할까요?",
                        QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                    return
            result = self.backups.manual(path)
        except ERRORS as error:
            QMessageBox.warning(self, "백업 실패", str(error))
            return
        self.refresh()
        QMessageBox.information(self, "백업 완료", f"백업 파일을 저장했습니다.\n{result.path}")

    def restore(self):
        name, _ = QFileDialog.getOpenFileName(self, "데이터 복원", str(self.backups.folder), FILTER)
        if name:
            self.restore_file(name)

    def confirm_restore(self, created):
        box = QMessageBox(self)
        box.setWindowTitle("데이터 복원")
        box.setIcon(QMessageBox.Warning)
        box.setText(f"백업 파일 정보\n생성 날짜  {created:%Y-%m-%d %H:%M:%S}")
        box.setInformativeText("복원 시 현재 데이터가 백업 시점의 데이터로 교체됩니다.\n"
                               "현재 데이터는 복원 전에 자동 백업됩니다.")
        cancel = box.addButton("취소", QMessageBox.RejectRole)
        restore = box.addButton("복원하기", QMessageBox.AcceptRole)
        box.setDefaultButton(cancel)
        box.setEscapeButton(cancel)
        box.exec()
        return box.clickedButton() is restore

    def restore_file(self, path):
        try:
            safety = self.backups.restore(path, self.confirm_restore)
        except ERRORS as error:
            self.refresh()
            QMessageBox.warning(self, "복원 중단", f"기존 데이터를 유지했습니다.\n{error}")
            return
        if safety:
            self.owner.reload_after_restore()
            self.refresh()
            QMessageBox.information(self, "복원 완료", f"데이터를 복원했습니다.\n복원 전 백업 파일\n{safety.path}")

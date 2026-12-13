"""경로 표시줄과 휴지통 화면."""

import sqlite3

from PySide6.QtCore import QDateTime, Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView, QFrame, QHeaderView, QHBoxLayout, QLabel, QLayout, QMenu,
    QMessageBox, QPushButton, QScrollArea, QStyle, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)


class Breadcrumbs(QScrollArea):
    navigate = Signal(object)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("현재 경로")
        self.setFrameShape(QFrame.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWidgetResizable(True)
        self.setObjectName("Breadcrumbs")
        self.setWidget(QWidget())
        self.widget().setObjectName("PathBar")
        self.row = QHBoxLayout(self.widget())
        self.row.setSizeConstraint(QLayout.SetMinimumSize)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(2)
        self.row.setAlignment(Qt.AlignLeft)
        self.path = []
        bar = self.horizontalScrollBar()
        bar.rangeChanged.connect(self.adjust_scroll)
        self.adjust_scroll(0, 0)

    def adjust_scroll(self, low, high):
        bar = self.horizontalScrollBar()
        self.setFixedHeight(34 + (bar.sizeHint().height() if high else 0))
        bar.setValue(high)

    def set_path(self, path):
        if self.path == path:
            return
        self.path = path
        while self.row.count():
            widget = self.row.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        for index, (key, name) in enumerate(path):
            if index:
                self.row.addWidget(QLabel("›"))
            link = QPushButton(name.replace("&", "&&"))
            link.setProperty("role", "PathLink")
            link.setProperty("current", index == len(path) - 1)
            link.setCursor(Qt.PointingHandCursor)
            link.clicked.connect(lambda checked=False, target=key: self.navigate.emit(target))
            self.row.addWidget(link)


class TrashView(QWidget):
    message = Signal(str)
    contents_changed = Signal()

    def __init__(self, trash):
        super().__init__()
        self.trash = trash
        self.setObjectName("Page")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 20, 26, 12)
        layout.setSpacing(12)
        header = QHBoxLayout()
        title = QLabel("휴지통")
        title.setObjectName("PageTitle")
        header.addWidget(title)
        header.addStretch()
        self.restore_button = QPushButton("복원")
        self.restore_button.setProperty("role", "PrimaryButton")
        self.restore_button.clicked.connect(self.restore)
        header.addWidget(self.restore_button)
        self.empty_button = QPushButton("휴지통 비우기")
        self.empty_button.clicked.connect(self.empty)
        header.addWidget(self.empty_button)
        layout.addLayout(header)
        notice = QLabel(f"삭제한 항목은 {trash.days}일 동안 보관됩니다. 원래 폴더가 없으면 ‘내 메모’로 복원됩니다.")
        notice.setWordWrap(True)
        notice.setObjectName("Muted")
        layout.addWidget(notice)
        self.listing = QTreeWidget()
        self.listing.setObjectName("TrashList")
        self.listing.setHeaderLabels(["이름", "원래 위치", "삭제한 날짜"])
        self.listing.setRootIsDecorated(False)
        self.listing.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.listing.header().setStretchLastSection(False)
        self.listing.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.listing.header().setSectionResizeMode(1, QHeaderView.Stretch)
        self.listing.header().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.listing.setContextMenuPolicy(Qt.CustomContextMenu)
        self.listing.customContextMenuRequested.connect(self.context_menu)
        self.listing.itemSelectionChanged.connect(self.update_buttons)
        layout.addWidget(self.listing)

    def update_buttons(self):
        self.restore_button.setEnabled(bool(self.listing.selectedItems()))
        self.empty_button.setEnabled(self.listing.topLevelItemCount() > 0)

    def refresh(self):
        entries = self.trash.entries()
        self.listing.clear()
        for row in entries:
            stamp = QDateTime.fromSecsSinceEpoch(row["deleted_at"]).toString("yyyy-MM-dd HH:mm")
            item = QTreeWidgetItem([row["name"], row["original_path"], stamp])
            icon = QStyle.SP_DirIcon if row["kind"] == "folder" else QStyle.SP_FileIcon
            item.setIcon(0, self.style().standardIcon(icon))
            item.setData(0, Qt.UserRole, row["id"])
            item.setToolTip(0, row["name"])
            item.setToolTip(1, row["original_path"])
            self.listing.addTopLevelItem(item)
        self.update_buttons()
        self.message.emit("" if entries else "휴지통이 비어 있습니다.")

    def context_menu(self, point):
        if self.listing.itemAt(point) is None:
            return
        menu = QMenu(self)
        restore = menu.addAction("복원")
        chosen = menu.exec(self.listing.viewport().mapToGlobal(point))
        menu.deleteLater()
        if chosen is restore:
            self.restore()

    def restore(self):
        keys = [item.data(0, Qt.UserRole) for item in self.listing.selectedItems()]
        if not keys:
            return
        try:
            self.trash.restore(keys)
            self.contents_changed.emit()
            self.refresh()
            self.message.emit(f"{len(keys)}개 항목을 복원했습니다.")
        except sqlite3.Error as error:
            self.message.emit(f"복원 실패 · {error}")

    def empty(self):
        if QMessageBox.question(self, "휴지통 비우기", "휴지통의 모든 항목을 영구 삭제할까요? 이 작업은 되돌릴 수 없습니다.",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.trash.empty()
            self.contents_changed.emit()
            self.refresh()
        except sqlite3.Error as error:
            self.message.emit(f"휴지통 비우기 실패 · {error}")

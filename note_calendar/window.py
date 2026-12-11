"""메모 목록과 편집기, 달력 사이의 이동 및 SQLite 자동 저장을 관리한다."""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QLocale, QSize, Qt, QTimer, QSignalBlocker
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCalendarWidget, QColorDialog, QComboBox, QInputDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QMenu, QTabBar,
    QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .folding import MemoBody
from .folders import FolderList, NoteList
from .storage import Store
from .agenda import DayAgenda, EventDialog
from .theme import CARD_HEIGHT, CARD_WIDTH, STYLESHEET


def label(text: str, name: str) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    return widget


def button(text: str, name: str, role: str) -> QPushButton:
    widget = QPushButton(text)
    widget.setObjectName(name)
    widget.setProperty("role", role)
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


class CardLine(QLabel):
    """카드 너비에 맞춰 말줄임표를 표시하고 원문은 편집기에 보존한다."""

    def __init__(self, text: str, name: str):
        super().__init__()
        self.full_text = text
        self.setObjectName(name)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.setText(self.fontMetrics().elidedText(
            self.full_text, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        ))


def note_card(draft: sqlite3.Row) -> QWidget:
    card = QWidget()
    card.setObjectName("NoteCard")
    # 카드 안의 글자를 눌러도 목록 항목이 클릭을 받는다.
    card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(5, 5, 5, 5)
    layout.setSpacing(4)
    preview = label(draft["body"][:1200].strip() or "본문 없음", "CardPreview")
    preview.setContentsMargins(12, 14, 12, 10)
    preview.setWordWrap(True)
    preview.setAlignment(Qt.AlignLeft | Qt.AlignTop)
    preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    layout.addWidget(preview, 1)
    title = CardLine(draft["title"].strip() or "제목 없는 메모", "CardTitle")
    title.setAlignment(Qt.AlignCenter)
    layout.addWidget(title)
    category_row = QHBoxLayout()
    category_row.setContentsMargins(4, 0, 4, 0)
    category_row.setSpacing(5)
    dot = QFrame()
    dot.setFixedSize(8, 8)
    dot.setStyleSheet(f"background-color: {draft['color']}; border-radius: 4px;")
    category_row.addWidget(dot)
    category_row.addWidget(CardLine(draft["category"], "CategoryLabel"), 1)
    layout.addLayout(category_row)
    return card


class MainWindow(QMainWindow):
    def __init__(self, db_path: Path | None = None):
        super().__init__()
        self.setObjectName("MainWindow")
        self.setWindowTitle("노트캘린더 2.0")
        self.resize(880, 660)
        self.setMinimumSize(450, 420)
        self.store = Store(db_path)
        self.folder_id = -1
        self.note_id = None
        self.revision = None
        self.dirty = False
        self.autosave = QTimer(self, singleShot=True, interval=450)
        self.autosave.timeout.connect(self.save_editor)

        root = QWidget()
        root.setObjectName("AppRoot")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self.build_navigation())
        self.pages = QStackedWidget()
        self.library = self.build_library()
        self.editor = self.build_editor()
        self.calendar_page = self.build_calendar()
        for page in (self.library, self.editor, self.calendar_page):
            self.pages.addWidget(page)
        layout.addWidget(self.pages)
        self.status = label("", "StatusLabel")
        self.status.setContentsMargins(26, 6, 16, 12)
        self.status.setWordWrap(True)
        self.status.installEventFilter(self.agenda)
        layout.addWidget(self.status)
        self.setCentralWidget(root)
        self.setStyleSheet(STYLESHEET)
        self.title_input.textChanged.connect(self.changed)
        self.body_input.textChanged.connect(self.changed)
        self.body_input.folds_changed.connect(self.changed)
        self.show_library()

    def build_navigation(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(20, 10, 24, 10)
        row.setSpacing(6)
        group = QButtonGroup(bar)
        self.notes_button = button("메모", "navNotes", "NavButton")
        self.calendar_button = button("캘린더", "navCalendar", "NavButton")
        for nav in (self.notes_button, self.calendar_button):
            nav.setCheckable(True)
            group.addButton(nav)
            row.addWidget(nav)
        row.addStretch()
        row.addWidget(label("노트캘린더", "Brand"))
        self.notes_button.clicked.connect(self.show_library)
        self.calendar_button.clicked.connect(self.show_calendar)
        return bar

    @staticmethod
    def page_layout() -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        page.setObjectName("Page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(26, 20, 26, 12)
        layout.setSpacing(12)
        return page, layout

    def build_library(self) -> QWidget:
        page, layout = self.page_layout()
        header = QHBoxLayout()
        header.addWidget(label("내 메모", "PageTitle"))
        self.note_count = label("", "Muted")
        header.addWidget(self.note_count)
        header.addStretch()
        new_note = button("+ 새 메모", "newNote", "PrimaryButton")
        new_note.clicked.connect(lambda: self.open_editor(None))
        header.addWidget(new_note)
        layout.addLayout(header)
        self.recent = QTabBar()
        self.recent.setAccessibleName("최근 메모")
        self.recent.setTabsClosable(True)
        self.recent.setExpanding(False)
        self.recent.setElideMode(Qt.ElideRight)
        self.recent.setUsesScrollButtons(True)
        self.recent.tabBarClicked.connect(self.open_recent)
        self.recent.tabCloseRequested.connect(self.close_recent)
        layout.addWidget(self.recent)
        self.filter_combo = QComboBox()
        self.filter_combo.setAccessibleName("목록 카테고리 필터")
        self.filter_combo.currentIndexChanged.connect(self.show_library)
        layout.addWidget(self.filter_combo)
        self.note_list = NoteList()
        self.note_list.setViewMode(NoteList.IconMode)
        self.note_list.setResizeMode(NoteList.Adjust)
        self.note_list.setMovement(NoteList.Static)
        self.note_list.setDragDropMode(QAbstractItemView.DragOnly)
        self.note_list.setDragEnabled(True)
        self.note_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.note_list.customContextMenuRequested.connect(self.card_menu)
        self.folder_list = FolderList(self.note_list)
        self.folder_list.setIconSize(QSize(22, 22))
        self.folder_list.currentItemChanged.connect(self.select_folder)
        self.folder_list.move_requested.connect(self.move_note)
        sidebar = QVBoxLayout()
        sidebar.addWidget(self.folder_list)
        new_folder = button("+ 폴더", "newFolder", "SecondaryButton")
        new_folder.clicked.connect(lambda: self.folder_dialog(None))
        self.rename_folder = button("이름 변경", "renameFolder", "SecondaryButton")
        self.rename_folder.clicked.connect(lambda: self.folder_dialog(self.folder_id))
        sidebar.addWidget(new_folder)
        sidebar.addWidget(self.rename_folder)
        columns = QHBoxLayout()
        columns.addLayout(sidebar, 1)
        layout.addLayout(columns, 1)
        self.note_list.setObjectName("noteList")
        self.note_list.setProperty("role", "NoteList")
        self.note_list.setAccessibleName("메모 목록")
        self.note_list.setSpacing(6)
        self.note_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.note_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.note_list.itemClicked.connect(self.open_card)
        self.note_list.itemActivated.connect(self.open_card)
        columns.addWidget(self.note_list, 4)
        return page

    def load_organizer(self):
        while self.recent.count():
            self.recent.removeTab(0)
        for note in self.store.recent_notes():
            title = note["title"].strip() or "제목 없는 메모"
            tab = self.recent.addTab(title.replace("&", "&&"))
            self.recent.setTabData(tab, note["id"])
            self.recent.setTabToolTip(tab, title)
        self.recent.setVisible(self.recent.count() > 0)
        with QSignalBlocker(self.folder_list):
            self.folder_list.clear()
            entries = [(-1, "전체 메모"), (None, "폴더 없음")]
            entries.extend((row["id"], row["name"]) for row in self.store.folders())
            for key, name in entries:
                item = QListWidgetItem(name, self.folder_list)
                if key not in (-1, None):
                    item.setIcon(self.folder_list.folder_icon)
                item.setData(Qt.UserRole, key)
                if key == self.folder_id:
                    self.folder_list.setCurrentItem(item)
        self.rename_folder.setEnabled(self.folder_id not in (None, -1))

    def open_recent(self, index):
        if index >= 0:
            try:
                for note in self.store.recent_notes():
                    if note["id"] == self.recent.tabData(index):
                        self.open_editor(note)
                        return
                self.show_library()
            except sqlite3.Error as error:
                self.status.setText(str(error))

    def close_recent(self, index):
        try:
            self.store.forget(self.recent.tabData(index))
            self.load_organizer()
        except sqlite3.Error as error:
            self.status.setText(str(error))

    def select_folder(self, item, previous):
        if item:
            self.folder_id = item.data(Qt.UserRole)
            self.show_library()

    def folder_dialog(self, key):
        name, ok = QInputDialog.getText(self, "폴더 이름 변경" if key else "폴더 생성",
                                        "폴더 이름", text=self.folder_list.currentItem().text() if key else "")
        if not ok:
            return
        try:
            self.folder_id = self.store.name_folder(name, key)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "폴더 저장 실패", "이미 사용한 이름입니다." if isinstance(error, sqlite3.IntegrityError) else str(error))
            return
        self.show_library()

    def card_menu(self, point):
        item = self.note_list.itemAt(point)
        if item is None:
            return
        menu = QMenu(self)
        targets = menu.addMenu("폴더로 이동")
        for index in range(1, self.folder_list.count()):
            folder = self.folder_list.item(index)
            action = targets.addAction(folder.text().replace("&", "&&"))
            action.setData(folder.data(Qt.UserRole))
        chosen = menu.exec(self.note_list.viewport().mapToGlobal(point))
        if chosen in targets.actions():
            self.move_note(item.data(Qt.UserRole), chosen.data())
        menu.deleteLater()

    def move_note(self, note_id, folder_id):
        try:
            self.store.move_note(note_id, folder_id)
        except sqlite3.Error as error:
            self.status.setText(f"이동 실패 · {error}")
            return
        self.show_library()

    def build_editor(self) -> QWidget:
        page, layout = self.page_layout()
        header = QHBoxLayout()
        back = button("‹  메모 목록", "backToNotes", "BackButton")
        back.clicked.connect(self.show_library)
        header.addWidget(back)
        header.addStretch()
        self.delete_button = button("삭제", "deleteNote", "SecondaryButton")
        self.delete_button.clicked.connect(self.delete_note)
        header.addWidget(self.delete_button)
        layout.addLayout(header)
        categories = QHBoxLayout()
        categories.addWidget(label("카테고리", "Muted"))
        self.category_combo = QComboBox()
        self.category_combo.setAccessibleName("메모 카테고리")
        self.category_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.category_combo.currentIndexChanged.connect(self.changed)
        categories.addWidget(self.category_combo, 1)
        add_category = button("+ 카테고리", "addCategory", "SecondaryButton")
        add_category.clicked.connect(self.create_category)
        categories.addWidget(add_category)
        layout.addLayout(categories)
        self.title_input = QLineEdit()
        self.title_input.setObjectName("editorTitle")
        self.title_input.setProperty("role", "EditorTitle")
        self.title_input.setAccessibleName("메모 제목")
        self.title_input.setPlaceholderText("메모 제목")
        layout.addWidget(self.title_input)
        self.body_input = MemoBody()
        self.body_input.schedule_requested.connect(self.schedule_selection)
        self.body_input.setObjectName("editorBody")
        self.body_input.setProperty("role", "EditorBody")
        self.body_input.setAccessibleName("메모 본문")
        self.body_input.setPlaceholderText("내용을 입력하세요")
        layout.addWidget(self.body_input)
        return page

    def build_calendar(self) -> QWidget:
        page, layout = self.page_layout()
        layout.addWidget(label("캘린더", "PageTitle"))
        calendar = QCalendarWidget()
        calendar.setObjectName("monthCalendar")
        calendar.setProperty("role", "Calendar")
        calendar.setLocale(QLocale("ko_KR"))
        calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        layout.addWidget(calendar, 1)
        self.agenda = DayAgenda(self.store, calendar)
        page.installEventFilter(self.agenda)
        layout.addWidget(self.agenda, 1)
        return page

    def open_card(self, item: QListWidgetItem):
        if self.pages.currentWidget() is self.library:
            self.open_editor(self.drafts[self.note_list.row(item)])

    def load_categories(self, combo, selected, *, include_all=False):
        entries = self.store.categories()
        with QSignalBlocker(combo):
            combo.clear()
            if include_all:
                combo.addItem("전체 카테고리", None)
            for category in entries:
                swatch = QPixmap(14, 14)
                swatch.fill(QColor(category["color"]))
                combo.addItem(QIcon(swatch), category["name"], category["id"])
            combo.setCurrentIndex(max(0, combo.findData(selected)))

    def create_category(self):
        name, accepted = QInputDialog.getText(self, "카테고리 생성", "카테고리 이름")
        if not accepted:
            return
        if not name.strip():
            QMessageBox.warning(self, "카테고리 생성", "이름을 입력해 주세요.")
            return
        color = QColorDialog.getColor(QColor("#17675c"), self, "카테고리 색상")
        if not color.isValid():
            return
        try:
            category_id = self.store.add_category(name, color.name())
            self.load_categories(self.category_combo, category_id)
        except sqlite3.IntegrityError:
            QMessageBox.warning(self, "카테고리 생성", "같은 이름의 카테고리가 있습니다.")
            return
        except sqlite3.Error as error:
            QMessageBox.warning(self, "카테고리 생성", str(error))
            return
        self.changed()

    def open_editor(self, note):
        self.note_id = note["id"] if note else None
        self.revision = note["revision"] if note else None
        category_id = note["category_id"] if note else self.filter_combo.currentData()
        try:
            self.load_categories(self.category_combo, category_id)
            ranges = self.store.fold_ranges(self.note_id, self.revision) if note else []
            if note:
                self.store.remember(self.note_id)
        except sqlite3.Error as error:
            self.status.setText(f"카테고리 열기 실패 · {error}")
            return
        self.title_input.setText(note["title"] if note else "")
        self.body_input.set_note(note["body"] if note else "", ranges)
        self.delete_button.setEnabled(note is not None)
        self.pages.setCurrentWidget(self.editor)
        self.title_input.setFocus()
        self.status.setText("입력하면 자동 저장됩니다.")

    def changed(self):
        if self.pages.currentWidget() is self.editor:
            self.dirty = True
            self.status.setText("저장 대기 중…")
            self.autosave.start()

    def save_editor(self):
        self.autosave.stop()
        if not self.dirty:
            return True
        title, body = self.title_input.text(), self.body_input.toPlainText()
        if self.note_id is None and not (title or body):
            self.dirty = False
            self.status.clear()
            return True
        try:
            self.note_id, self.revision = self.store.save(
                self.note_id, self.revision, title, body, self.category_combo.currentData(),
                folds=self.body_input.fold_ranges(), folder_id=None if self.folder_id == -1 else self.folder_id)
        except sqlite3.Error as error:
            self.status.setText(f"저장 실패 · {error}")
            return False
        self.dirty = False
        self.delete_button.setEnabled(True)
        self.status.setText("저장됨")
        return True

    def flush_editor(self):
        if self.pages.currentWidget() is self.editor:
            QGuiApplication.inputMethod().commit()
            if not self.save_editor():
                self.notes_button.setChecked(True)
                return False
        return True

    def schedule_selection(self, text):
        if not self.flush_editor():
            return
        dialog = EventDialog(self.store, self.agenda.calendar.selectedDate(), None, self,
                             source_note_id=self.note_id, selection=text)
        if dialog.exec() == EventDialog.Accepted:
            self.agenda.refresh()
            self.status.setText(f"{dialog.day.text().strip()} 일정에 추가했습니다.")
        dialog.deleteLater()
        self.body_input.setFocus()

    def delete_note(self):
        if QMessageBox.question(self, "메모 삭제", "이 메모를 삭제할까요?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        try:
            self.store.delete(self.note_id, self.revision)
        except sqlite3.Error as error:
            self.status.setText(f"삭제 실패 · {error}")
            return
        self.autosave.stop()
        self.dirty = False
        self.note_id = None
        self.pages.setCurrentWidget(self.library)
        self.show_library()

    def show_library(self):
        if not self.flush_editor():
            return
        try:
            category_id = self.filter_combo.currentData()
            self.load_categories(self.filter_combo, category_id, include_all=True)
            self.load_organizer()
            self.drafts = self.store.notes(self.filter_combo.currentData(), self.folder_id)
        except sqlite3.Error as error:
            self.status.setText(f"목록 열기 실패 · {error}")
            return
        self.pages.setCurrentWidget(self.library)
        self.notes_button.setChecked(True)
        self.status.clear()
        self.note_list.clear()
        for draft in self.drafts:
            item = QListWidgetItem(self.note_list)
            item.setSizeHint(QSize(CARD_WIDTH, CARD_HEIGHT))
            item.setData(Qt.UserRole, draft["id"])
            item.setData(Qt.ItemDataRole.AccessibleTextRole,
                         f"{draft['category']}, {draft['title'] or '제목 없는 메모'}")
            self.note_list.setItemWidget(item, note_card(draft))
            if draft["id"] == self.note_id:
                self.note_list.setCurrentItem(item)
        self.note_count.setText(f"{len(self.drafts)}개")

    def show_calendar(self):
        if self.flush_editor():
            self.pages.setCurrentWidget(self.calendar_page)
            self.agenda.show_month()
            self.calendar_button.setChecked(True)
            self.status.clear()

    def closeEvent(self, event):
        if not self.flush_editor():
            choice = QMessageBox.question(self, "저장 실패",
                "편집 내용을 유지하고 다시 시도하려면 ‘아니요’를 누르세요. 변경을 버리고 종료할까요?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if choice != QMessageBox.Yes:
                event.ignore()
                return
        self.store.db.close()
        event.accept()

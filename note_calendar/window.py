"""메모 목록과 편집기, 달력 사이의 이동 및 SQLite 자동 저장을 관리한다."""

import sqlite3
from pathlib import Path

from PySide6.QtCore import QCollator, QDate, QDateTime, QEvent, QLocale, QSettings, QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QGuiApplication, QTextCursor
from PySide6.QtWidgets import (
    QAbstractItemView, QApplication, QBoxLayout, QButtonGroup, QCalendarWidget, QInputDialog, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidgetItem, QSplitter, QMessageBox, QMenu, QTabBar,
    QPushButton, QSizePolicy, QStackedWidget, QStyle, QVBoxLayout, QWidget,
)

from .backup import Backups
from .settings import ERRORS, SettingsDialog, settings_icon
from .companion import companion_icon
from .editor_tools import EditorTools
from .folding import MemoBody
from .folders import NoteList
from .library_widgets import Breadcrumbs, TrashView
from .storage import Store
from .agenda import DayAgenda, EventCalendar, EventDialog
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
        self.set_full_text(self.full_text)

    def set_full_text(self, text):
        self.full_text = text
        self.setText(self.fontMetrics().elidedText(
            self.full_text, Qt.TextElideMode.ElideRight, self.contentsRect().width()
        ))


def library_card(title_text, modified="", body=None, icon=None, *, pinned=False) -> QWidget:
    card = QWidget()
    card.setObjectName("NoteCard")
    # 카드 안의 글자를 눌러도 목록 항목이 클릭을 받는다.
    card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(5, 5, 5, 5)
    layout.setSpacing(4)
    if icon is None:
        preview = label(body[:1200].strip() or "본문 없음", "CardPreview")
        preview.setContentsMargins(12, 14, 12, 10)
        preview.setWordWrap(True)
        preview.setAlignment(Qt.AlignLeft | Qt.AlignTop)
    else:
        preview = label("", "FolderPreview")
        preview.setPixmap(icon.pixmap(80, 80))
        preview.setAlignment(Qt.AlignCenter)
    preview.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
    layout.addWidget(preview, 1)
    title = CardLine(title_text, "CardTitle")
    title.setAlignment(Qt.AlignCenter)
    layout.addWidget(title)
    if modified or pinned:
        details = QHBoxLayout()
        details.setAlignment(Qt.AlignCenter)
        if pinned:
            details.addWidget(label("고정", "Pinned"))
        local = QDateTime.fromString(modified, Qt.ISODateWithMs).toLocalTime()
        if local.isValid():
            date_line = label(local.toString("yyyy-MM-dd"), "CardDate")
            date_line.setToolTip(local.toString("yyyy-MM-dd HH:mm"))
            details.addWidget(date_line)
        layout.addLayout(details)
    return card


class Workspace(QWidget):
    """한쪽 패널의 탐색, 편집, 자동 저장 상태. 저장소는 본창과 공유한다."""

    def __init__(self, store, parent=None):
        super().__init__(parent)
        self.companion = parent
        self.is_auxiliary = parent is not None
        self.companion_button = None
        self.store = store
        self.setMinimumSize(450, 420)
        self.folder_id = None
        self.history = []
        self.history_index = -1
        self.restoring_history = False
        self.name_order = QCollator(QLocale("ko_KR"))
        self.name_order.setNumericMode(True)
        self.name_order.setCaseSensitivity(Qt.CaseInsensitive)
        self.sort_order = self.store.sort_order()
        self.descending = self.store.sort_descending(self.sort_order)
        self.clipboard_cards = []
        self.cutting = False
        self.folder_icon = NoteList.folder_icon()
        self.note_id = None
        self.revision = None
        self.dirty = False
        self.autosave = QTimer(self, singleShot=True, interval=450)
        self.autosave.timeout.connect(self.save_editor)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        root = self.root = QWidget()
        root.setMinimumSize(450, 420)
        root.setObjectName("AppRoot")
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        if self.is_auxiliary:
            self.close_button = button("×", "closeCompanion", "CloseButton")
            self.close_button.setAccessibleName("추가 화면만 닫기")
            self.close_button.setToolTip("추가 화면만 닫기")
            self.close_button.setFixedSize(44, 32)
            self.close_button.clicked.connect(parent.close_companion)
            layout.addWidget(self.close_button, 0, Qt.AlignRight)
        else:
            layout.addWidget(self.build_navigation())
        self.pages = QStackedWidget()
        self.library = self.build_library()
        self.editor = self.build_editor()
        self.calendar_page = self.build_calendar()
        self.trash_page = TrashView(self.store.trash)
        for page in (self.library, self.editor, self.calendar_page, self.trash_page):
            self.pages.addWidget(page)
        layout.addWidget(self.pages)
        self.status = label("", "StatusLabel")
        self.trash_page.message.connect(self.status.setText)
        self.trash_page.contents_changed.connect(self.publish_trash_change)
        self.agenda.events_changed.connect(self.publish_events)
        self.status.setContentsMargins(26, 6, 16, 12)
        self.status.setWordWrap(True)
        self.status.installEventFilter(self.agenda)
        self.status.setContextMenuPolicy(Qt.CustomContextMenu)
        self.status.customContextMenuRequested.connect(
            lambda point: self.creation_menu(self.status.mapToGlobal(point)))
        footer = QHBoxLayout()
        self.position_label = label("", "StatusLabel")
        self.position_label.setContentsMargins(26, 6, 0, 12)
        self.position_label.hide()
        footer.addWidget(self.position_label)
        footer.addWidget(self.status, 1)
        layout.addLayout(footer)
        self.pages.currentChanged.connect(self.update_footer)
        self.update_footer()
        self.body_input.cursorPositionChanged.connect(self.update_position)
        self.body_input.textChanged.connect(self.update_count)
        self.body_length = 0
        if parent is None:
            self.splitter = QSplitter(Qt.Horizontal)
            self.splitter.setHandleWidth(7)
            self.splitter.setChildrenCollapsible(False)
            self.splitter.addWidget(root)
            outer.addWidget(self.splitter)
            self.setStyleSheet(STYLESHEET)
        else:
            outer.addWidget(root)
        self.title_input.textChanged.connect(self.changed)
        self.body_input.textChanged.connect(self.changed)
        self.body_input.folds_changed.connect(self.changed)
        self.body_input.ink.changed.connect(self.changed)
        self.body_input.zoom_changed.connect(self.update_position)
        self.show_library()
        QApplication.instance().installEventFilter(self)

    def update_navigation(self):
        if self.is_auxiliary:
            return
        current = self.pages.currentWidget()
        active = {self.calendar_page: self.calendar_button, self.trash_page: self.trash_button}
        active.get(current, self.notes_button).setChecked(True)

    def update_footer(self):
        self.update_navigation()
        if self.companion_button:
            target = "메모" if self.pages.currentWidget() is self.calendar_page else "캘린더"
            self.companion_button.setToolTip("추가 화면 닫기" if self.companion else f"{target} 화면 열기")
        editing = self.pages.currentWidget() is self.editor
        self.position_label.setVisible(editing)
        self.status.setAlignment((Qt.AlignRight if editing else Qt.AlignLeft) | Qt.AlignVCenter)
        if editing:
            self.update_count()

    def update_count(self):
        self.body_length = len(self.body_input.toPlainText())
        self.update_position()

    def update_position(self):
        cursor = self.body_input.textCursor()
        line = cursor.blockNumber() + 1
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.StartOfBlock, QTextCursor.KeepAnchor)
        column = len(cursor.selectedText()) + 1
        self.position_label.setText(f"{line}줄   {column}열    ·    총 {self.body_length:,}자    ·    {self.body_input.zoom}%")

    def record_page(self, page, note_id=None):
        entry = (page, self.folder_id, note_id, self.search.text())
        if self.restoring_history or (self.history and self.history[self.history_index] == entry):
            return
        self.history[self.history_index + 1:] = [entry]
        self.history_index += 1

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize and watched is self.root:
            self.adjust_pages(event.size())
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            page = self.pages.currentWidget()
            point = event.position().toPoint()
            if (watched in (page, self.status, self.position_label, self.breadcrumbs.widget(),
                            self.tools, self.tools.replace_row, self.location, self.note_count)
                    or (watched is self.recent and self.recent.tabAt(point) < 0)):
                if watched.childAt(point) is None:
                    if page is self.library:
                        self.note_list.clearSelection()
                        self.note_list.setCurrentRow(-1)
                    elif page is self.editor:
                        self.title_input.deselect()
                        cursor = self.body_input.textCursor()
                        cursor.clearSelection()
                        self.body_input.setTextCursor(cursor)
        if event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonRelease, QEvent.MouseButtonDblClick):
            if (event.button() in (Qt.BackButton, Qt.ForwardButton)
                    and isinstance(watched, QWidget)
                    and (watched is self or watched is self.root or self.root.isAncestorOf(watched))
                    and not QApplication.activeModalWidget() and not QApplication.activePopupWidget()):
                if not self.is_auxiliary and event.type() != QEvent.MouseButtonRelease:
                    self.visit_history(-1 if event.button() == Qt.BackButton else 1)
                event.accept()
                return True
        return super().eventFilter(watched, event)

    def visit_history(self, step):
        index = self.history_index + step
        if not 0 <= index < len(self.history) or not self.flush_editor():
            return
        previous_folder = self.folder_id
        previous_query = self.search.text()
        self.restoring_history = True
        try:
            while 0 <= index < len(self.history):
                page, folder_id, note_id, query = self.history[index]
                folder_exists = folder_id is None or self.store.folder(folder_id) is not None
                note = self.store.note(note_id) if note_id is not None else None
                if (page == "library" and not folder_exists) or (note_id is not None and note is None):
                    index += step
                    continue
                self.folder_id = folder_id if folder_exists else None
                self.set_search(query)
                if page == "editor":
                    opened = self.open_editor(note)
                elif page == "trash":
                    opened = self.show_trash()
                elif page == "calendar":
                    opened = self.show_calendar()
                else:
                    opened = self.show_library()
                if opened:
                    self.history_index = index
                else:
                    self.folder_id = previous_folder
                    self.set_search(previous_query)
                break
        except sqlite3.Error as error:
            self.folder_id = previous_folder
            self.set_search(previous_query)
            self.status.setText(f"탐색 실패 · {error}")
        finally:
            self.restoring_history = False

    def build_navigation(self) -> QWidget:
        bar = QFrame()
        bar.setObjectName("TopBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 10, 12, 10)
        row.setSpacing(6)
        group = QButtonGroup(bar)
        self.notes_button = button("메모", "navNotes", "NavButton")
        self.calendar_button = button("캘린더", "navCalendar", "NavButton")
        self.trash_button = button("휴지통", "navTrash", "NavButton")
        self.trash_button.setIcon(self.style().standardIcon(QStyle.SP_TrashIcon))
        self.trash_button.clicked.connect(self.show_trash)
        for nav in (self.notes_button, self.calendar_button, self.trash_button):
            nav.setCheckable(True)
            group.addButton(nav)
            row.addWidget(nav)
        self.settings_button = button("", "navSettings", "SettingsButton")
        self.settings_button.setIcon(settings_icon())
        self.settings_button.setIconSize(QSize(21, 21))
        self.settings_button.setAccessibleName("설정")
        self.settings_button.setToolTip("설정 · 데이터 관리")
        self.settings_button.setFixedSize(32, 32)
        self.settings_button.clicked.connect(self.open_settings)
        row.addWidget(self.settings_button)
        row.addStretch()
        row.addWidget(label("노트캘린더", "Brand"))
        self.companion_button = button("", "openCompanion", "CompanionButton")
        self.companion_button.setAccessibleName("추가 창 열기")
        self.companion_button.setIcon(companion_icon())
        self.companion_button.setIconSize(QSize(29, 29))
        self.companion_button.setFixedSize(34, 34)
        self.companion_button.clicked.connect(self.open_companion)
        row.addWidget(self.companion_button)
        self.notes_button.clicked.connect(self.show_library)
        self.calendar_button.clicked.connect(self.show_calendar)
        return bar

    def publish_events(self):
        other = self.companion
        if other and other.pages.currentWidget() is other.calendar_page:
            other.agenda.refresh_selection()
        elif other and other.pages.currentWidget() is other.editor:
            other.refresh_links()

    def refresh_links(self):
        try:
            self.body_input.links.sync(self.store.event_links(self.note_id))
        except sqlite3.Error as error:
            self.status.setText(f"일정 위치 조회 실패 · {error}")

    def publish_library(self):
        other = self.companion
        if not other or other.pages.currentWidget() is not other.library:
            return
        try:
            other.sort_order = other.store.sort_order()
            other.descending = other.store.sort_descending(other.sort_order)
        except sqlite3.Error as error:
            other.status.setText(f"정렬 설정 조회 실패 · {error}")
            return
        other.note_list.refresh_preserving_selection(other.show_library)

    def publish_trash_change(self):
        other = self.companion
        if not other:
            return
        self.publish_library()
        self.publish_events()
        try:
            if other.pages.currentWidget() is other.trash_page:
                other.trash_page.refresh()
            elif (other.pages.currentWidget() is other.editor and other.note_id is not None
                  and not other.dirty and other.store.note(other.note_id) is None):
                other.note_id = None
                other.show_library()
                other.status.setText("다른 창에서 이 메모를 휴지통으로 옮겼습니다.")
        except sqlite3.Error as error:
            other.status.setText(f"변경 사항 조회 실패 · {error}")

    def editing_note(self, note_id):
        return self.pages.currentWidget() is self.editor and self.note_id == note_id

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
        page.setContextMenuPolicy(Qt.CustomContextMenu)
        page.customContextMenuRequested.connect(self.library_background_menu)
        self.library_header = QBoxLayout(QBoxLayout.LeftToRight)
        search_row = QHBoxLayout()
        self.location = CardLine("내 메모", "PageTitle")
        self.location.setMinimumWidth(104)
        self.location.setMaximumWidth(200)
        search_row.addWidget(self.location, 1)
        self.search = QLineEdit()
        self.search.setObjectName("librarySearch")
        self.search.setPlaceholderText("폴더 및 메모 이름 검색")
        self.search.setAccessibleName("폴더 및 메모 이름 검색")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.search_changed)
        search_row.addWidget(self.search, 2)
        self.library_header.addLayout(search_row, 1)
        header = QHBoxLayout()
        self.note_count = label("", "Muted")
        header.addWidget(self.note_count)
        header.addStretch()
        self.new_folder = button("+ 폴더", "newFolder", "SecondaryButton")
        self.new_folder.clicked.connect(lambda: self.folder_dialog(None))
        header.addWidget(self.new_folder)
        self.sort_button = button("정렬 기준", "sortLibrary", "SecondaryButton")
        sort_menu = QMenu(self.sort_button)
        for order, caption in (("name", "이름순"), ("modified", "수정한 날짜순")):
            action = sort_menu.addAction(caption)
            action.setData(order)
            action.setCheckable(True)
        sort_menu.addSeparator()
        for direction, caption in (("asc", "오름차순"), ("desc", "내림차순")):
            action = sort_menu.addAction(caption)
            action.setData(direction)
            action.setCheckable(True)
        sort_menu.triggered.connect(lambda action: self.change_sort(action.data()))
        self.sort_button.setMenu(sort_menu)
        header.addWidget(self.sort_button)
        new_note = button("+ 새 메모", "newNote", "PrimaryButton")
        new_note.clicked.connect(self.create_note)
        header.addWidget(new_note)
        self.library_header.addLayout(header)
        layout.addLayout(self.library_header)
        self.recent = QTabBar()
        self.recent.setAccessibleName("최근 메모")
        self.recent.setTabsClosable(True)
        self.recent.setExpanding(False)
        self.recent.setElideMode(Qt.ElideRight)
        self.recent.setUsesScrollButtons(True)
        self.recent.tabBarClicked.connect(self.open_recent)
        self.recent.tabCloseRequested.connect(self.close_recent)
        layout.addWidget(self.recent)
        self.breadcrumbs = Breadcrumbs()
        self.breadcrumbs.navigate.connect(self.go_folder)
        layout.addWidget(self.breadcrumbs)
        self.note_list = NoteList()
        self.note_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.note_list.delete_requested.connect(lambda: self.trash_selected(confirm=False))
        self.note_list.cut_requested.connect(lambda: self.copy_selected(cut=True))
        self.note_list.copy_requested.connect(self.copy_selected)
        self.note_list.paste_requested.connect(self.paste_cards)
        self.note_list.setViewMode(NoteList.IconMode)
        self.note_list.setResizeMode(NoteList.Adjust)
        self.note_list.setMovement(NoteList.Static)
        self.note_list.setDragDropMode(QAbstractItemView.DragDrop)
        self.note_list.viewport().setAcceptDrops(True)
        self.note_list.setDefaultDropAction(Qt.MoveAction)
        self.note_list.setDropIndicatorShown(False)
        self.note_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.note_list.customContextMenuRequested.connect(self.card_menu)
        self.note_list.move_requested.connect(self.move_card)
        self.note_list.setObjectName("noteList")
        self.note_list.setProperty("role", "NoteList")
        self.note_list.setAccessibleName("메모 목록")
        self.note_list.setSpacing(6)
        self.note_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.note_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.note_list.open_requested.connect(self.open_card)
        layout.addWidget(self.note_list, 1)
        return page

    def adjust_pages(self, size):
        direction = QBoxLayout.TopToBottom if size.width() < 760 else QBoxLayout.LeftToRight
        self.library_header.setDirection(direction)
        compact = size.height() < 540
        self.calendar_title.setVisible(not compact)
        layout = self.calendar_page.layout()
        layout.setContentsMargins(*((16, 4, 16, 2) if compact else (26, 20, 26, 12)))
        layout.setSpacing(4 if compact else 12)

    def set_search(self, text):
        with QSignalBlocker(self.search):
            self.search.setText(text)

    def search_changed(self, text):
        # Typing edits the current visit, without creating a history entry per letter.
        self.history[self.history_index] = ("library", self.folder_id, None, text)
        self.show_library()

    def load_organizer(self):
        while self.recent.count():
            self.recent.removeTab(0)
        for note in self.store.recent_notes():
            title = note["title"].strip() or "제목 없는 메모"
            tab = self.recent.addTab(title.replace("&", "&&"))
            self.recent.setTabData(tab, note["id"])
            self.recent.setTabToolTip(tab, title)
        self.recent.setVisible(self.recent.count() > 0 and not self.search.text().strip())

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
            self.publish_library()
            self.load_organizer()
        except sqlite3.Error as error:
            self.status.setText(str(error))

    def change_sort(self, order):
        try:
            if order in ("asc", "desc"):
                self.store.set_direction(self.sort_order, order == "desc")
            else:
                self.store.set_sort_order(order)
                self.sort_order = order
            self.descending = self.store.sort_descending(self.sort_order)
        except sqlite3.Error as error:
            self.status.setText(f"정렬 설정 저장 실패 · {error}")
            self.update_sort_menu()
            return
        self.show_library()
        self.publish_library()

    def update_sort_menu(self):
        direction = "desc" if self.descending else "asc"
        for action in self.sort_button.menu().actions():
            action.setChecked(action.data() in (self.sort_order, direction))

    def create_note(self):
        self.search.clear()
        self.open_editor(None)

    def library_background_menu(self, point):
        if self.library.childAt(point) is None:
            self.creation_menu(self.library.mapToGlobal(point))

    def creation_menu(self, position):
        if self.pages.currentWidget() is not self.library:
            return
        menu = QMenu(self)
        folder = menu.addAction("새 폴더")
        note = menu.addAction("새 메모")
        paste = menu.addAction("붙여넣기") if self.clipboard_cards else None
        chosen = menu.exec(position)
        menu.deleteLater()
        if chosen is folder:
            self.folder_dialog()
        elif chosen is note:
            self.create_note()
        elif paste and chosen is paste:
            self.paste_cards()

    def folder_dialog(self, folder=None):
        name, ok = QInputDialog.getText(self, "폴더 이름 변경" if folder else "폴더 생성",
                                        "폴더 이름", text=folder["name"] if folder else "")
        if not ok:
            return
        try:
            self.store.name_folder(name, folder["id"] if folder else None, parent_id=self.folder_id)
        except (ValueError, sqlite3.Error) as error:
            QMessageBox.warning(self, "폴더 저장 실패", "같은 위치에 사용 중인 이름입니다." if isinstance(error, sqlite3.IntegrityError) else str(error))
            return
        self.publish_library()
        if folder is None and self.search.text():
            self.search.clear()
        else:
            self.show_library()

    def rename_note(self, row):
        title, ok = QInputDialog.getText(self, "메모 이름 변경", "메모 제목", text=row["title"])
        if ok:
            if self.companion and self.companion.editing_note(row["id"]):
                self.companion.title_input.setText(title)
                self.companion.flush_editor()
                return
            try:
                folds = self.store.fold_ranges(row["id"], row["revision"])
                self.store.save(row["id"], row["revision"], title, row["body"],
                                folds=folds, rich_body=row["rich_body"], ink=row["ink"])
            except sqlite3.Error as error:
                self.status.setText(f"이름 변경 실패 · {error}")
                return
            self.show_library()
            self.publish_library()

    def card_menu(self, point):
        item = self.note_list.itemAt(point)
        if item is None:
            self.creation_menu(self.note_list.viewport().mapToGlobal(point))
            return
        kind = item.data(NoteList.kind_role)
        if kind == "parent":
            return
        if not item.isSelected():
            self.note_list.clearSelection()
            self.note_list.setCurrentItem(item)
            item.setSelected(True)
        cards = self.note_list.selected_cards()
        row = item.data(Qt.UserRole)
        menu = QMenu(self)
        pinned = all(data["pinned"] for _, data in cards)
        pin = menu.addAction("상단 고정 해제" if pinned else "상단 고정")
        rename = menu.addAction("이름 변경") if len(cards) == 1 else None
        cut = menu.addAction("잘라내기")
        copy = menu.addAction("복사")
        paste = menu.addAction("붙여넣기") if self.clipboard_cards else None
        remove = menu.addAction("삭제")
        chosen = menu.exec(self.note_list.viewport().mapToGlobal(point))
        menu.deleteLater()
        if chosen is None:
            return
        if chosen is pin:
            try:
                self.store.pin_cards([(k, data["id"]) for k, data in cards], not pinned)
            except sqlite3.Error as error:
                self.status.setText(f"고정 설정 실패 · {error}")
                return
            self.show_library()
            self.publish_library()
        elif chosen is rename:
            if kind == "folder":
                self.folder_dialog(row)
            else:
                self.rename_note(row)
        elif chosen is cut:
            self.copy_selected(cut=True)
        elif chosen is copy:
            self.copy_selected()
        elif chosen is paste:
            self.paste_cards()
        elif chosen is remove:
            self.trash_selected()

    def copy_selected(self, *, cut=False):
        cards = self.note_list.selected_cards()
        if not cards:
            return
        try:
            self.clipboard_cards = cards if cut else self.store.copy_cards(cards)
            self.cutting = cut
            action = "잘라내기" if cut else "복사"
            self.status.setText(f"{action} · 항목 {len(self.clipboard_cards)}개를 붙여넣을 위치를 선택하세요.")
        except sqlite3.Error as error:
            self.status.setText(f"복사 실패 · {error}")

    def paste_cards(self):
        if not self.clipboard_cards:
            return
        try:
            if self.cutting:
                self.store.move_cards(self.clipboard_cards, self.folder_id)
                self.clipboard_cards = []
                self.cutting = False
            else:
                self.store.paste_cards(self.clipboard_cards, self.folder_id)
        except sqlite3.IntegrityError:
            self.status.setText("같은 이름의 폴더가 있거나 대상 위치가 없습니다.")
            return
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f"붙여넣기 실패 · {error}")
            return
        self.set_search("")
        self.show_library()
        self.publish_library()
        self.status.setText("붙여넣었습니다.")

    def trash_selected(self, *, confirm=True):
        cards = self.note_list.selected_cards()
        if not cards:
            return
        if confirm and QMessageBox.question(
                self, "휴지통으로 이동", f"선택한 항목 {len(cards)}개를 휴지통으로 옮길까요?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        # 다른 창의 편집을 먼저 저장한다. 버전이 바뀌면 기존 삭제 검증에서 중단된다.
        if self.companion and not self.companion.flush_editor():
            self.status.setText("다른 창의 메모를 저장하지 못해 삭제를 중단했습니다.")
            return
        try:
            self.store.trash.move(cards)
        except sqlite3.Error as error:
            self.status.setText(f"휴지통 이동 실패 · {error}")
            return
        self.show_library()
        self.publish_trash_change()
        self.status.setText("휴지통으로 옮겼습니다.")

    def move_card(self, cards, folder_id):
        try:
            self.store.move_cards(cards, folder_id)
        except sqlite3.IntegrityError:
            self.status.setText("이동할 위치의 폴더 이름 또는 존재 여부를 확인해 주세요.")
            return
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f"이동 실패 · {error}")
            return
        self.show_library()
        self.publish_library()

    def build_editor(self) -> QWidget:
        page, layout = self.page_layout()
        header = QHBoxLayout()
        back = button("‹  메모 목록", "backToNotes", "BackButton")
        back.clicked.connect(self.show_library)
        layout.setContentsMargins(16, 10, 16, 2)
        layout.setSpacing(6)
        header.addWidget(back)
        self.delete_button = button("삭제", "deleteNote", "SecondaryButton")
        self.delete_button.clicked.connect(self.delete_note)
        header.addWidget(self.delete_button)
        layout.addLayout(header)
        self.title_input = QLineEdit()
        self.title_input.setObjectName("editorTitle")
        self.title_input.setProperty("role", "EditorTitle")
        self.title_input.setAccessibleName("메모 제목")
        self.title_input.setPlaceholderText("메모 제목")
        header.insertWidget(1, self.title_input, 1)
        self.body_input = MemoBody()
        self.body_input.schedule_requested.connect(self.schedule_selection)
        self.body_input.event_requested.connect(self.open_linked_event)
        self.body_input.setObjectName("editorBody")
        self.body_input.setProperty("role", "EditorBody")
        self.body_input.setAccessibleName("메모 본문")
        self.body_input.setPlaceholderText("내용을 입력하세요")
        self.tools = EditorTools(self.body_input, page)
        layout.addWidget(self.tools)
        layout.addWidget(self.body_input, 1)
        return page

    def build_calendar(self) -> QWidget:
        page, layout = self.page_layout()
        self.calendar_title = label("캘린더", "PageTitle")
        layout.addWidget(self.calendar_title)
        calendar = EventCalendar()
        calendar.setMinimumHeight(232)
        calendar.setObjectName("monthCalendar")
        calendar.setProperty("role", "Calendar")
        calendar.setLocale(QLocale("ko_KR"))
        calendar.setVerticalHeaderFormat(QCalendarWidget.VerticalHeaderFormat.NoVerticalHeader)
        layout.addWidget(calendar, 1)
        self.agenda = DayAgenda(self.store, calendar)
        self.agenda.source_requested.connect(self.open_event_source)
        self.agenda.setMinimumHeight(78)
        self.calendar_title.installEventFilter(self.agenda)
        page.installEventFilter(self.agenda)
        layout.addWidget(self.agenda, 1)
        return page

    def open_linked_event(self, event_id):
        try:
            day = self.store.linked_event_date(self.note_id, event_id)
        except sqlite3.Error as error:
            self.status.setText(f"일정 조회 실패 · {error}")
            return
        if not day:
            self.refresh_links()
            self.status.setText("일정이 삭제되었거나 메모 연결이 해제되었습니다.")
            return
        target = self.companion or self
        if target.pages.currentWidget() is not target.calendar_page and not target.show_calendar():
            return
        target.agenda.reveal_event(QDate.fromString(day, Qt.ISODate), event_id, detail=True)
        target.agenda.list.setFocus()

    def open_event_source(self, event_id):
        try:
            note = self.store.event_source(event_id)
            if note is None:
                self.agenda.refresh(event_id)
                self.status.setText("원본 메모가 삭제되었거나 일정 연결이 해제되었습니다.")
                return
            folder = self.store.note_folder(note["id"])
        except sqlite3.Error as error:
            self.status.setText(f"원본 메모 조회 실패 · {error}")
            return
        target = self.companion or self
        if target.editing_note(note["id"]):
            # 같은 메모를 다시 읽으면 아직 자동 저장되지 않은 입력과 실행 취소 이력이 사라진다.
            target.reveal_source(event_id)
            return
        if not target.flush_editor():
            return
        previous_folder, query = target.folder_id, target.search.text()
        target.folder_id = folder
        target.set_search("")
        if not target.open_editor(note):
            target.folder_id = previous_folder
            target.set_search(query)
            return
        target.reveal_source(event_id)

    def reveal_source(self, event_id):
        if not self.body_input.links.reveal(event_id):
            self.status.setText("원본 메모를 열었지만 등록한 문장의 위치를 확인할 수 없습니다.")

    def open_card(self, item: QListWidgetItem):
        if self.pages.currentWidget() is not self.library:
            return
        row = item.data(Qt.UserRole)
        if item.data(NoteList.kind_role) == "note":
            self.open_editor(row)
        else:
            self.go_folder(row["id"])

    def go_folder(self, folder_id):
        self.folder_id = folder_id
        self.set_search("")
        self.show_library()
        self.note_list.setFocus()

    def open_editor(self, note):
        if note and self.companion and self.companion.editing_note(note["id"]):
            self.companion.body_input.setFocus()
            return False
        if not self.flush_editor():
            return False
        try:
            links = self.store.event_links(note["id"]) if note else []
            ink = self.body_input.ink.decode(note["ink"]) if note else None
            ranges = self.store.fold_ranges(note["id"], note["revision"]) if note else []
            if note:
                self.store.remember(note["id"])
        except (ValueError, sqlite3.Error) as error:
            self.status.setText(f"메모 열기 실패 · {error}")
            return False
        self.note_id = note["id"] if note else None
        self.revision = note["revision"] if note else None
        self.title_input.setText(note["title"] if note else "")
        self.tools.reset()
        self.body_input.set_note(note["body"] if note else "", ranges,
                                 note["rich_body"] if note else None, ink)
        self.body_input.links.sync(links, reset=True)
        self.autosave.stop()
        self.dirty = False
        self.delete_button.setEnabled(note is not None)
        self.pages.setCurrentWidget(self.editor)
        self.title_input.setFocus()
        self.status.setText("입력하면 자동 저장됩니다.")
        self.record_page("editor", self.note_id)
        if note:
            self.publish_library()
        return True

    def changed(self):
        if self.pages.currentWidget() is self.editor:
            self.dirty = True
            self.status.setText("저장 대기 중…")
            self.autosave.start()

    def save_editor(self):
        self.autosave.stop()
        if self.body_input.ink.active is not None:
            self.autosave.start()
            return False
        if not self.dirty:
            return True
        title, body = self.title_input.text(), self.body_input.toPlainText()
        if self.note_id is None and not (title or body or self.body_input.ink.strokes):
            self.dirty = False
            self.status.clear()
            return True
        try:
            self.note_id, self.revision = self.store.save(
                self.note_id, self.revision, title, body,
                folds=self.body_input.fold_ranges(), folder_id=self.folder_id,
                rich_body=self.body_input.toHtml(), ink=self.body_input.ink.dump(),
                links=self.body_input.links.dump())
        except sqlite3.Error as error:
            self.status.setText(f"저장 실패 · {error}")
            return False
        self.dirty = False
        self.delete_button.setEnabled(True)
        if self.history and self.history[self.history_index][0] == "editor":
            self.history[self.history_index] = ("editor", self.folder_id, self.note_id, self.search.text())
        self.status.setText("저장됨")
        self.publish_library()
        return True

    def flush_editor(self):
        if self.pages.currentWidget() is self.editor:
            self.body_input.ink.finish()
            QGuiApplication.inputMethod().commit()
            if not self.save_editor():
                self.update_navigation()
                return False
        return True

    def schedule_selection(self, text):
        if not self.flush_editor():
            return
        cursor = self.body_input.textCursor()
        start = cursor.selectionStart() if cursor.selection().toPlainText() == text else None
        dialog = EventDialog(self.store, self.agenda.calendar.selectedDate(), None, self,
                             source_note_id=self.note_id, selection=text, source_start=start)
        if dialog.exec() == EventDialog.Accepted:
            self.agenda.refresh()
            other = self.companion
            if other and other.pages.currentWidget() is other.calendar_page:
                other.agenda.reveal_event(QDate.fromString(dialog.iso_day(), Qt.ISODate), dialog.event_id)
            self.status.setText(f"{dialog.day.text().strip()} 일정에 추가했습니다.")
            self.refresh_links()
            cursor.clearSelection()
            self.body_input.setTextCursor(cursor)
        dialog.deleteLater()
        self.body_input.setFocus()

    def delete_note(self):
        if QMessageBox.question(self, "휴지통으로 이동", "이 메모를 휴지통으로 옮길까요?",
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        if not self.flush_editor():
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
        self.publish_trash_change()

    def show_library(self):
        if not self.flush_editor():
            return
        try:
            self.load_organizer()
            current = self.store.folder(self.folder_id)
            if current is None:
                self.folder_id = None
            path = self.store.folder_path(self.folder_id)
            query = self.search.text().strip()
            if query:
                folders, notes = self.store.search_names(self.folder_id, query)
            else:
                folders = self.store.folders(self.folder_id)
                notes = self.store.notes(self.folder_id)
            self.drafts = self.sorted_rows(notes, "title")
        except sqlite3.Error as error:
            self.status.setText(f"목록 열기 실패 · {error}")
            return
        self.pages.setCurrentWidget(self.library)
        self.status.clear()
        self.note_list.clear()
        self.update_sort_menu()
        self.location.set_full_text(current["name"] if current else "내 메모")
        self.breadcrumbs.set_path(path)
        if current and not query:
            self.add_card("parent", {"id": current["parent_id"]}, "‹ 상위 폴더로")
        for folder in self.sorted_rows(folders, "name"):
            self.add_card("folder", folder, folder["name"])
        for draft in self.drafts:
            self.add_card("note", draft, draft["title"].strip() or "제목 없는 메모")
        if query:
            count = len(folders) + len(self.drafts)
            self.note_count.setText(f"결과 {count}개")
            if not count:
                self.status.setText("이름이 일치하는 폴더나 메모가 없습니다.")
        else:
            self.note_count.setText(f"메모 {len(self.drafts)}개")
        self.record_page("library")
        return True

    def sorted_rows(self, rows, field):
        def sort_key(row):
            if self.sort_order == "name":
                value = self.name_order.sortKey(row[field].strip() or "제목 없는 메모")
            else:
                value = row["updated_at"]
            return value, row["id"]

        ordered = sorted(rows, key=sort_key, reverse=self.descending)
        return sorted(ordered, key=lambda row: not row["pinned"])

    def add_card(self, kind, row, title):
        item = QListWidgetItem(self.note_list)
        item.setSizeHint(QSize(CARD_WIDTH, CARD_HEIGHT))
        item.setData(NoteList.kind_role, kind)
        item.setData(Qt.UserRole, dict(row))
        pinned = kind != "parent" and row["pinned"]
        description = f"폴더 {title}" if kind == "folder" else title
        item.setData(Qt.AccessibleTextRole, f"고정, {description}" if pinned else description)
        if kind == "note":
            card = library_card(title, row["updated_at"], body=row["body"] or ("손글씨 메모" if row["ink"] else ""),
                                pinned=pinned)
            if row["id"] == self.note_id:
                self.note_list.setCurrentItem(item)
        else:
            card = library_card(title, row["updated_at"] if kind == "folder" else "",
                                icon=self.folder_icon, pinned=pinned)
        self.note_list.setItemWidget(item, card)

    def show_trash(self):
        if not self.flush_editor():
            return False
        try:
            self.trash_page.refresh()
        except sqlite3.Error as error:
            self.status.setText(f"휴지통 열기 실패 · {error}")
            return False
        self.pages.setCurrentWidget(self.trash_page)
        self.record_page("trash")
        return True

    def show_calendar(self):
        if self.flush_editor():
            self.pages.setCurrentWidget(self.calendar_page)
            self.agenda.show_month()
            self.status.clear()
            self.record_page("calendar")
            return True
        return False

    def can_close(self):
        if self.flush_editor():
            return True
        return QMessageBox.question(self, "저장 실패",
            "편집 내용을 유지하고 다시 시도하려면 ‘아니요’를 누르세요. 변경을 버리고 닫을까요?",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes


class MainWindow(Workspace):
    def __init__(self, db_path: Path | None = None):
        super().__init__(Store(db_path))
        self.backups = Backups(self.store)
        self.setObjectName("MainWindow")
        self.setWindowTitle("노트캘린더")
        # 기기별 화면 설정은 백업 대상인 메모 DB와 분리한다.
        path = self.store.path.with_suffix(".window.ini")
        self.window_settings = QSettings(str(path), QSettings.IniFormat)
        size = self.window_settings.value("size")
        if not isinstance(size, QSize) or size.isEmpty():
            size = QSize(880, 660)
        else:
            size = size.boundedTo(self.screen().availableSize())
        self.resize(size.expandedTo(self.minimumSize()))
        if self.window_settings.value("maximized", False, type=bool):
            self.setWindowState(Qt.WindowMaximized)

    def save_window_size(self):
        size = self.normalGeometry().size()
        if size.isEmpty():
            size = self.size()
        if self.companion:
            # 오른쪽 패널을 열면서 자동 확장된 폭은 단일 화면에 적용하지 않는다.
            size.setWidth(self.single_width)
        self.window_settings.setValue("size", size)
        self.window_settings.setValue("maximized", self.isMaximized())
        self.window_settings.sync()

    def open_settings(self):
        if not self.flush_editor() or (self.companion and not self.companion.flush_editor()):
            QMessageBox.warning(self, "설정", "메모 저장 실패로 데이터 관리를 열 수 없습니다.")
            return
        dialog = SettingsDialog(self)
        dialog.exec()
        dialog.deleteLater()

    def reload_after_restore(self):
        # 이전 편집기, 예약된 저장, 복사한 카드, 탐색 기록이 같은 ID의 복원본을 덮지 않게 한다.
        if self.companion:
            self.remove_companion()
            if not self.isMaximized() and not self.isFullScreen():
                self.resize(self.single_width, self.height())
        self.autosave.stop()
        self.pages.setCurrentWidget(self.library)
        self.note_id = self.revision = self.folder_id = None
        self.dirty = self.cutting = False
        self.clipboard_cards.clear()
        self.history.clear()
        self.history_index = -1
        self.set_search("")
        self.title_input.clear()
        self.tools.reset()
        self.body_input.set_note("", [])
        self.sort_order = self.store.sort_order()
        self.descending = self.store.sort_descending(self.sort_order)
        self.agenda.show_month()
        self.trash_page.listing.clear()
        self.show_library()
        self.status.setText("백업 시점의 데이터를 복원했습니다.")

    def open_companion(self):
        if self.companion:
            self.close_companion()
            return
        if not self.flush_editor():
            return
        self.single_width = self.normalGeometry().width()
        self.initial_split_width = None
        gap = self.splitter.handleWidth()
        if not self.isMaximized() and not self.isFullScreen():
            area = self.screen().availableGeometry()
            frame = self.frameGeometry()
            preferred = self.window_settings.value("splitWidth", 0, type=int)
            width = min(preferred or 2 * self.width() + gap, area.width() - frame.width() + self.width())
            self.resize(max(2 * self.root.minimumWidth() + gap, width), self.height())
            self.initial_split_width = self.width()
            self.move(max(area.left(), min(self.x(), area.right() + 1 - self.frameGeometry().width())), self.y())
        other = Workspace(self.store, self)
        self.companion = other
        if self.pages.currentWidget() is not self.calendar_page:
            other.show_calendar()
        self.splitter.addWidget(other)
        self.splitter.setSizes([self.width() // 2, self.width() // 2])
        other.show()
        self.companion_button.setAccessibleName("추가 화면 닫기")
        self.companion_button.setIcon(companion_icon(True))
        self.update_footer()

    def close_companion(self):
        if self.companion and self.companion.can_close():
            self.remove_companion()
            if not self.isMaximized() and not self.isFullScreen():
                self.resize(self.single_width, self.height())

    def remove_companion(self):
        # 자동 확장 후 사용자가 직접 조절한 폭은 다음 분할 화면에서만 복원한다.
        width = self.normalGeometry().width()
        if self.initial_split_width is not None and width != self.initial_split_width:
            self.window_settings.setValue("splitWidth", width)
            self.window_settings.sync()
        other = self.companion
        other.autosave.stop()
        QApplication.instance().removeEventFilter(other)
        other.hide()
        other.companion = self.companion = None
        other.deleteLater()
        self.companion_button.setAccessibleName("추가 창 열기")
        self.companion_button.setIcon(companion_icon())
        self.update_footer()

    def closeEvent(self, event):
        if not self.can_close() or (self.companion and not self.companion.can_close()):
            event.ignore()
            return
        try:
            self.backups.auto()
        except ERRORS as error:
            if QMessageBox.question(self, "자동 백업 실패",
                    f"{error}\n자동 백업 없이 종료할까요?", QMessageBox.Yes | QMessageBox.No,
                    QMessageBox.No) != QMessageBox.Yes:
                event.ignore()
                return
        self.save_window_size()
        if self.companion:
            self.remove_companion()
        self.autosave.stop()
        QApplication.instance().removeEventFilter(self)
        self.store.db.close()
        event.accept()

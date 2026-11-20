"""메모 목록, 편집기, 달력 사이의 이동과 실행 중인 초안을 관리한다."""

from dataclasses import dataclass

from PySide6.QtCore import QLocale, QSize, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView, QButtonGroup, QCalendarWidget, QFrame, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QPlainTextEdit,
    QPushButton, QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

from .theme import CARD_HEIGHT, CATEGORY_COLORS, STYLESHEET


@dataclass
class Draft:
    title: str
    body: str
    category: str = "미분류"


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


def note_card(draft: Draft) -> QWidget:
    card = QWidget()
    card.setObjectName("NoteCard")
    # 카드 안의 글자를 눌러도 목록 항목이 클릭을 받는다.
    card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    layout = QVBoxLayout(card)
    layout.setContentsMargins(20, 9, 20, 9)
    layout.setSpacing(2)
    category = label(f"●  {draft.category}", "CategoryLabel")
    category.setStyleSheet(f"color: {CATEGORY_COLORS[draft.category]};")
    layout.addWidget(category)
    layout.addWidget(CardLine(draft.title.strip() or "제목 없는 메모", "CardTitle"))
    preview = " ".join(draft.body.split()) or "본문 없음"
    layout.addWidget(CardLine(preview, "CardPreview"))
    return card


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setObjectName("MainWindow")
        self.setWindowTitle("노트캘린더 1.0")
        self.resize(880, 660)
        self.setMinimumSize(450, 420)
        self.drafts = [
            Draft("발표 자료 점검", "팀 발표 전에 확인할 것\n자료 출처를 정리하고 발표 순서를 맞춰 보기.", "수업"),
            Draft("주말에 읽을 책", "도서관에 들르면 읽고 싶은 책을 골라 두기.", "개인"),
        ]
        self.current_note: Draft | None = None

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
        status = label("1단계 미리보기 · 편집한 메모는 앱을 닫으면 사라집니다.", "StatusLabel")
        status.setContentsMargins(26, 6, 16, 12)
        status.setWordWrap(True)
        layout.addWidget(status)
        self.setCentralWidget(root)
        self.setStyleSheet(STYLESHEET)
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
        self.note_list = QListWidget()
        self.note_list.setObjectName("noteList")
        self.note_list.setProperty("role", "NoteList")
        self.note_list.setAccessibleName("메모 목록")
        self.note_list.setSpacing(4)
        self.note_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.note_list.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.note_list.itemClicked.connect(self.open_card)
        self.note_list.itemActivated.connect(self.open_card)
        layout.addWidget(self.note_list)
        return page

    def build_editor(self) -> QWidget:
        page, layout = self.page_layout()
        header = QHBoxLayout()
        back = button("‹  메모 목록", "backToNotes", "BackButton")
        back.clicked.connect(self.show_library)
        header.addWidget(back)
        header.addStretch()
        self.editor_category = label("", "CategoryLabel")
        header.addWidget(self.editor_category)
        layout.addLayout(header)
        self.title_input = QLineEdit()
        self.title_input.setObjectName("editorTitle")
        self.title_input.setProperty("role", "EditorTitle")
        self.title_input.setAccessibleName("메모 제목")
        self.title_input.setPlaceholderText("메모 제목")
        layout.addWidget(self.title_input)
        self.body_input = QPlainTextEdit()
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
        layout.addWidget(label("날짜별 일정 관리는 3단계에서 추가됩니다.", "Muted"))
        return page

    def open_card(self, item: QListWidgetItem):
        if self.pages.currentWidget() is self.library:
            self.open_editor(self.drafts[self.note_list.row(item)])

    def open_editor(self, note: Draft | None):
        self.current_note = note
        self.title_input.setText(note.title if note else "")
        self.body_input.setPlainText(note.body if note else "")
        category = note.category if note else "미분류"
        self.editor_category.setText(f"●  {category}")
        self.editor_category.setStyleSheet(f"color: {CATEGORY_COLORS[category]};")
        self.pages.setCurrentWidget(self.editor)
        self.title_input.setFocus()

    def keep_editor_draft(self):
        """편집기를 떠날 때 마지막 입력까지 읽어 현재 실행의 목록에 반영한다."""
        if self.pages.currentWidget() is not self.editor:
            return
        QGuiApplication.inputMethod().commit()
        title = self.title_input.text()
        body = self.body_input.toPlainText()
        if self.current_note is not None:
            self.current_note.title = title
            self.current_note.body = body
        elif title or body:
            self.current_note = Draft(title, body)
            self.drafts.insert(0, self.current_note)

    def show_library(self):
        self.keep_editor_draft()
        self.pages.setCurrentWidget(self.library)
        self.notes_button.setChecked(True)
        self.note_list.clear()
        for draft in self.drafts:
            item = QListWidgetItem(self.note_list)
            item.setSizeHint(QSize(0, CARD_HEIGHT))
            item.setData(Qt.ItemDataRole.AccessibleTextRole,
                         f"{draft.category}, {draft.title or '제목 없는 메모'}")
            self.note_list.setItemWidget(item, note_card(draft))
            if draft is self.current_note:
                self.note_list.setCurrentItem(item)
        self.note_count.setText(f"{len(self.drafts)}개")

    def show_calendar(self):
        self.keep_editor_draft()
        self.pages.setCurrentWidget(self.calendar_page)
        self.calendar_button.setChecked(True)

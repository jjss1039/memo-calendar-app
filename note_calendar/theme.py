"""노트캘린더 화면의 공통 색상, 카드 크기, Qt 스타일."""

from string import Template


CARD_WIDTH = 162
CARD_HEIGHT = 264

CATEGORY_COLORS = {
    "미분류": "#526068",
    "수업": "#275F93",
    "개인": "#805226",
}

_PALETTE = {
    "canvas": "#F6F7F4",
    "surface": "#FFFFFF",
    "text": "#1C302E",
    "secondary": "#52645F",
    "line": "#CDD6D1",
    "accent": "#17675C",
    "accent_dark": "#104C44",
    "focus": "#187868",
    "tint": "#E3F2EB",
    "hover": "#F0F6F2",
    "disabled_bg": "#E7EBE8",
    "disabled_text": "#687770",
}

STYLESHEET = Template("""
QWidget {
    font-family: "Malgun Gothic";
    font-size: 14px;
    color: $text;
}
QMainWindow#MainWindow, QWidget#AppRoot, QWidget#Page {
    background: $canvas;
}
QWidget#TopBar {
    background: $surface;
    border-bottom: 1px solid $line;
}
QLabel {
    background: transparent;
}
QListWidget#AgendaList {
    background: $canvas;
    border: 1px solid $line;
}
QListWidget#AgendaList::item {
    background: $surface;
    padding: 5px;
}
QListWidget#AgendaList::item:selected {
    background: $tint;
    color: $text;
}
QLabel#Brand {
    font-size: 20px;
    font-weight: bold;
    color: $accent_dark;
}
QLabel#PageTitle {
    font-size: 30px;
    font-weight: bold;
}
QLabel#SectionTitle {
    font-size: 17px;
    font-weight: bold;
}
QLabel#Muted, QLabel#EmptyHint, QLabel#CardPreview {
    color: $secondary;
}
QLabel#StatusLabel {
    font-size: 13px;
    color: $secondary;
}

QPushButton {
    min-height: 24px;
    padding: 4px 13px;
    border: 1px solid $line;
    border-radius: 7px;
    background: $surface;
    color: $text;
}
QPushButton:hover {
    background: $hover;
}
QPushButton:pressed {
    background: $tint;
}
QPushButton[role="NavButton"], QPushButton[role="BackButton"] {
    background: transparent;
    border-color: transparent;
    color: $secondary;
}
QPushButton[role="NavButton"]:hover, QPushButton[role="BackButton"]:hover {
    background: $hover;
    color: $accent_dark;
}
QPushButton[role="NavButton"]:checked {
    background: $tint;
    color: $accent_dark;
    font-weight: bold;
}
QPushButton[role="PrimaryButton"] {
    background: $accent;
    border-color: $accent;
    color: white;
    font-weight: bold;
}
QPushButton[role="PrimaryButton"]:hover, QPushButton[role="PrimaryButton"]:pressed {
    background: $accent_dark;
}
QPushButton:focus, QPushButton[role="NavButton"]:focus, QPushButton[role="BackButton"]:focus {
    border-color: $focus;
}
QPushButton[role="PrimaryButton"]:focus {
    border: 2px solid $text;
    padding: 3px 12px;
}
QPushButton:disabled, QPushButton[role="PrimaryButton"]:disabled,
QPushButton[role="NavButton"]:disabled, QPushButton[role="BackButton"]:disabled {
    background: $disabled_bg;
    color: $disabled_text;
    border-color: $line;
}

QListWidget[role="NoteList"] {
    background: $canvas;
    border: none;
    padding: 0;
}
QListWidget[role="NoteList"]::item {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
}
QListWidget[role="NoteList"]::item:hover {
    background: $hover;
    border-color: $focus;
}
QListWidget[role="NoteList"]::item:selected, QListWidget[role="NoteList"]::item:focus {
    background: $tint;
    border: 2px solid $focus;
}
QWidget#NoteCard {
    background: transparent;
}
QLabel#CardPreview {
    background: $surface;
    border: 1px solid $line;
    border-radius: 10px;
    font-size: 13px;
    color: $text;
}
QListWidget#FolderList {
    background: $canvas;
    border: none;
    outline: none;
}
QListWidget#FolderList::item {
    padding: 7px 4px;
    border: 1px solid transparent;
    border-radius: 5px;
}
QListWidget#FolderList::item:selected {
    background: #e2e5e3;
    color: $text;
}
QListWidget#FolderList::item:focus { border-color: $focus; }
QLabel#CategoryLabel {
    font-size: 12px;
    font-weight: bold;
}
QLabel#CardTitle {
    font-size: 15px;
    font-weight: bold;
}
QWidget#Panel {
    background: $surface;
    border: 1px solid $line;
    border-radius: 10px;
}
QLineEdit[role="EditorTitle"], QPlainTextEdit[role="EditorBody"] {
    background: $surface;
    color: $text;
    selection-background-color: $accent;
    selection-color: white;
    border: 1px solid $line;
    border-radius: 8px;
    padding: 10px 14px;
}
QLineEdit[role="EditorTitle"] {
    font-size: 22px;
    font-weight: bold;
}
QPlainTextEdit[role="EditorBody"] {
    font-size: 16px;
}
QLineEdit[role="EditorTitle"]:focus, QPlainTextEdit[role="EditorBody"]:focus {
    border-color: $focus;
}
QCalendarWidget[role="Calendar"] {
    background: $surface;
}
QCalendarWidget QWidget#qt_calendar_navigationbar {
    background: $hover;
}
QCalendarWidget QToolButton {
    background: $hover;
    color: $text;
    font-weight: bold;
    padding: 4px;
    border: 1px solid transparent;
    border-radius: 4px;
}
QCalendarWidget QToolButton:hover, QCalendarWidget QToolButton:focus {
    background: $tint;
    border-color: $focus;
}
QCalendarWidget QAbstractItemView {
    background: $surface;
    alternate-background-color: $hover;
    color: $text;
    selection-background-color: $accent;
    selection-color: white;
    border: none;
}
QCalendarWidget QMenu, QCalendarWidget QSpinBox {
    background: $surface;
    color: $text;
}
QCalendarWidget QMenu::item:selected {
    background: $tint;
    color: $accent_dark;
}
""").substitute(_PALETTE)

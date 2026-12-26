"""노트캘린더 화면의 공통 색상, 카드 크기, Qt 스타일."""

from string import Template


CARD_WIDTH = 162
CARD_HEIGHT = 264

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
QWidget#MainWindow, QWidget#AppRoot, QWidget#Page {
    background: $canvas;
}
QSplitter::handle:horizontal {
    background: $line;
    margin: 0 2px;
}
QSplitter::handle:horizontal:hover {
    background: $focus;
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
QPushButton#closeCompanion {
    background: transparent;
    color: $secondary;
    border: 0;
    border-radius: 0;
    font-size: 20px;
    padding: 0;
}
QPushButton#closeCompanion:hover, QPushButton#closeCompanion:pressed {
    color: white;
    background: #C42B1C;
}
QDialog#Settings {
    background: $canvas;
}
QFrame#DataAction {
    background: $surface;
    border: 1px solid $line;
    border-radius: 10px;
}
QPushButton#navSettings, QPushButton#openCompanion {
    padding: 0;
    background: transparent;
    border: 1px solid transparent;
    border-radius: 17px;
}
QPushButton#navSettings:hover, QPushButton#navSettings:focus,
QPushButton#openCompanion:hover, QPushButton#openCompanion:focus {
    background: $tint;
    border-color: $focus;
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

QScrollArea#Breadcrumbs, QWidget#PathBar {
    background: $canvas;
    border: none;
}
QPushButton[role="PathLink"] {
    background: transparent;
    color: $secondary;
    border: 1px solid transparent;
    padding: 1px 6px;
}
QPushButton[role="PathLink"][current="true"] {
    color: $accent_dark;
    font-weight: bold;
}
QPushButton[role="PathLink"]:hover, QPushButton[role="PathLink"]:focus {
    background: $tint;
    border-color: $line;
}
QTreeWidget#TrashList {
    background: $surface;
    border: 1px solid $line;
    border-radius: 8px;
}
QTreeWidget#TrashList::item { padding: 8px 4px; }
QTreeWidget#TrashList::item:selected { background: $tint; color: $text; }
QTreeWidget#TrashList QHeaderView::section {
    background: $hover;
    border: none;
    padding: 8px;
    color: $secondary;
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
QLabel#CardDate {
    font-size: 12px;
    color: $secondary;
}
QLabel#Pinned {
    color: $accent_dark;
    background: $tint;
    border-radius: 4px;
    padding: 1px 5px;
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
QLineEdit#librarySearch {
    background: $surface;
    border: 1px solid $line;
    border-radius: 16px;
    padding: 6px 12px;
    min-height: 20px;
    selection-background-color: $accent;
    selection-color: white;
}
QLineEdit#librarySearch:focus { border-color: $focus; }
QLineEdit[role="EditorTitle"], QTextEdit[role="EditorBody"] {
    background: $surface;
    color: $text;
    selection-background-color: $accent;
    selection-color: white;
    border: 1px solid $line;
    border-radius: 8px;
    padding: 10px 14px;
}
QWidget#Modes QPushButton { padding: 1px 10px; min-width: 25px; min-height: 27px; }
QWidget#EditorTools QWidget#Modes QPushButton:checked { background: $accent; color: white; border-color: $accent; }
QWidget#PenBar QToolButton {
    border: 1px solid transparent;
    border-radius: 5px;
    background: transparent;
}
QWidget#PenBar QToolButton:hover { background: $hover; border-color: $line; }
QWidget#PenBar QToolButton:checked { background: $tint; border-color: $focus; }
QWidget#PenBar QToolButton:disabled { color: $disabled_text; }
QWidget#PenBar QToolButton::menu-indicator { image: none; }
QWidget#PenBar, QWidget#FormatBar {
    background: $surface;
    border: 1px solid $line;
    border-radius: 7px;
}
QWidget#FormatBar QToolButton {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 5px;
}
QWidget#FormatBar QToolButton::menu-indicator { image: none; }
QWidget#FormatBar QToolButton:hover { background: $hover; border-color: $line; }
QWidget#FormatBar QToolButton:checked, QWidget#FormatBar QToolButton:pressed {
    background: $tint;
    border-color: $focus;
}
QWidget#FormatBar QComboBox {
    background: $surface;
    border: 1px solid $line;
    border-radius: 5px;
    min-height: 25px;
    padding: 0px 3px;
}
QWidget#FormatBar QComboBox::drop-down {
    border: none;
    width: 18px;
}
QWidget#FormatBar QComboBox:focus { border-color: $focus; }
QWidget#FormatBar QComboBox QLineEdit {
    padding: 0;
    border: none;
    background: $surface;
    min-height: 20px;
    font-size: 13px;
}
QWidget#FormatBar QComboBox QAbstractItemView {
    background: $surface;
    selection-background-color: $tint;
    selection-color: $text;
    min-width: 75px;
}
QLineEdit#bodySearch, QLineEdit#replaceWith {
    min-height: 24px;
    padding: 1px 9px;
    background: $surface;
    border: 1px solid $line;
    border-radius: 6px;
}
QLineEdit#bodySearch:focus, QLineEdit#replaceWith:focus { border-color: $focus; }
QWidget#EditorTools QPushButton { padding: 1px 9px; min-height: 24px; }
QWidget#EditorTools QPushButton:checked { background: $tint; color: $accent_dark; border-color: $focus; }
QLineEdit[role="EditorTitle"] {
    padding: 4px 12px;
    font-size: 20px;
    font-weight: bold;
}
QTextEdit[role="EditorBody"] {
    font-size: 12pt;
    padding-left: 12px;
    padding-right: 2px;
}
QToolButton#FoldButton {
    padding: 0;
    border: none;
    border-radius: 3px;
    color: $accent;
    background: transparent;
    font-size: 12px;
}
QToolButton#FoldButton:hover, QToolButton#FoldButton:focus { background: $tint; }
QToolButton#FoldButton::menu-indicator { image: none; }
QFrame#FoldEnd {
    background: transparent;
    border: none;
    border-right: 3px solid $accent_dark;
    border-bottom: 3px solid $accent_dark;
}
QLineEdit[role="EditorTitle"]:focus, QTextEdit[role="EditorBody"]:focus {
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

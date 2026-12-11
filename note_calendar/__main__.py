import sys
import sqlite3

from PySide6.QtWidgets import QApplication, QMessageBox

from note_calendar.window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("노트캘린더")
    app.setApplicationVersion("1.0")
    try:
        window = MainWindow()
    except (OSError, sqlite3.Error) as error:
        QMessageBox.critical(None, "노트캘린더", f"메모 저장소를 열 수 없습니다.\n{error}")
        return 1
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

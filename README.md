# 노트캘린더 1.0

Windows 11에서 메모를 카드로 찾아 열고, 메모 속 약속을 일정으로 옮기는 개인용 데스크톱 앱이다. 제출 기한은 2026년 12월 16일이다.

**2단계 메모 관리까지 구현했다.** 메모 카드를 눌러 편집하거나 **+ 새 메모**로 작성한다. 입력을 450ms 멈추면 SQLite에 자동 저장한다. 메모 목록이나 캘린더로 이동하거나 창을 닫을 때도 대기 중인 입력을 저장한다. 데이터 파일은 Windows 사용자 폴더의 `%LOCALAPPDATA%\MemoCalendar\memo-calendar.db`에 있다.

## Windows PowerShell에서 실행

이 프로젝트 폴더에서 실행한다. 확인한 환경은 Windows 11 x64, Python 3.14.0, PySide6 6.12.0이다. 첫 설치에는 인터넷 연결이 필요하다.

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m note_calendar
```

가상환경과 의존성이 준비된 뒤에는 마지막 줄만 실행한다. GUI와 테스트에 필요한 Qt Widgets와 Qt Test는 공식 PySide6 Essentials 배포 패키지에 들어 있다. [PySide6 Essentials](https://pypi.org/project/PySide6-Essentials/6.12.0/)

## 첫 화면에서 확인할 동작

1. 목록의 예시 카드 두 장에서 카테고리 색·이름, 제목, 본문 미리보기를 확인한다. 카드를 한 번 클릭하거나 방향키와 Enter로 연다.
2. **메모**로 목록에 돌아온 뒤 **+ 새 메모**를 누른다. 제목과 여러 줄 본문을 입력한다.
3. 편집기의 **+ 카테고리**에서 이름과 색상을 정한다. 새 카테고리가 현재 메모에 선택된다. 목록의 카테고리 필터에서 같은 분류만 확인할 수 있다.
4. **캘린더**로 이동한 뒤 **메모**를 누른다. 목록에서 방금 작성한 카드를 다시 열어 마지막 줄까지 확인한다.

5. 마지막 줄을 수정한 직후 창을 닫고 다시 실행해 내용을 확인한다. 삭제하려면 편집기의 **삭제**에서 확인한다.

자동 UI 테스트는 같은 환경에서 다음 명령으로 실행한다. 테스트용 창이 잠시 열렸다가 닫힌다.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

## 코드와 기록

| 파일 | 역할 |
| --- | --- |
| [앱 시작점](note_calendar/__main__.py) | Qt 앱과 메인 윈도우를 만들고 입력 이벤트를 받는 루프를 시작한다. |
| [메인 윈도우](note_calendar/window.py) | 세 화면을 만들고 하나씩 표시한다. 편집 중 타이머와 화면 전환·종료 처리가 같은 저장 함수를 호출한다. |
| [SQLite 저장소](note_calendar/storage.py) | 카테고리·메모의 생성과 조회, 수정·삭제 트랜잭션을 처리한다. |
| [화면 스타일](note_calendar/theme.py) | 카테고리 색, 카드 높이, 글꼴과 버튼 상태를 모아 둔다. |
| [화면 전환 테스트](tests/test_navigation.py) | 버튼·카드·키보드·한글 입력 이벤트로 화면과 데이터 보존을 검증한다. |
| [설계 문서](docs/design.md) | 승인된 기술과 메모 중심 UI, 메모·카테고리·일정의 데이터 구조, 우클릭 등록 동작을 설명한다. |
| [개발 기록](docs/development-log.md) | 설계 변경, 실제 실행·실패·수정·재검증, 후속 단계와 보고서 근거를 기록한다. |

날짜별 일정 관리는 3단계, 선택한 메모 텍스트의 우클릭 일정 등록은 4단계, 통합 검증은 5단계에 진행한다. Windows exe의 단일 파일·폴더형 선택과 배포본 검증은 6단계에 진행한다.

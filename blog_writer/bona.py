"""보나IP(BONANET) 창을 **키보드로 몰아서** 고정 IP 를 바꾼다.

    ┌ 보나IP - changyong112 ──────────┐
    │ IP            ! ID  상태  일수   │
    │ ☑ 183.78.139.168 @1 사용  3일    │  ← 0번 줄
    │ ☐ 121.126.236.142 @2 대기 3일    │  ← 1번 줄
    └─────────────────────────────────┘

Tab 으로 목록까지 가서, 화살표로 줄을 고르고, 스페이스로 실행한다.

⚠️ **좌표(마우스)로 하지 않는다.** 창이 자주 움직인다 — 실측하는 동안에도 세 번
   움직였다. 그때마다 엉뚱한 자리를 누르게 된다. 키보드는 창이 어디 있든 상관없다.

⚠️ **키를 보내기 전에 매번 "보나IP 창이 앞에 있는지" 확인한다.** 이게 제일 중요한
   안전장치다. 사람이 중간에 다른 창을 누르면 스페이스가 **그쪽 프로그램에** 꽂힌다.
   앞에 없으면 그 자리에서 멈춘다.

⚠️ **바꿔 놓고 됐다고 믿지 않는다.** 창의 '현재 IP' 칸과 **밖에서 보이는 실제 IP**
   를 둘 다 재서 원하는 값일 때만 성공으로 친다. 둘이 다르면 멈춘다. 모르고
   넘어가면 엉뚱한 IP 로 네이버에 로그인한다.

⚠️ **돌아가는 동안 PC 를 쓰면 안 된다.** 키가 진짜로 눌린다. 실측에서 사람이
   마우스를 같이 쓰는 바람에 커서가 엉뚱한 데로 가서 한참 헤맸다.

창 속을 **읽는 것**은 메시지로 되고, 그건 PC 를 쓰고 있어도 안전하다.
"""
from __future__ import annotations

import ctypes
import json
import time
from ctypes import wintypes
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
#: 줄 ↔ IP 대응을 적어 두는 곳 (`calibrate` 가 만든다)
ROWS_FILE = BASE_DIR / "bona_rows.json"

WINDOW_TITLE = "보나IP"
LIST_CLASS = "SysListView32"
EDIT_CLASS = "Edit"

# Tab 을 몇 번까지 눌러 목록을 찾을지. 실측에서 자식 창이 25개였다
MAX_TABS = 30
# IP 가 실제로 바뀔 때까지 기다리는 시간
SWITCH_WAIT = 40.0

user32 = ctypes.windll.user32


class _Rect(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class _GuiInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", _Rect)]


# ── 창 찾기·읽기 (사람이 PC 를 써도 안전하다) ─────────────
def find_window() -> int | None:
    """보나IP 창 손잡이. 없으면 None."""
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            if buffer.value.startswith(WINDOW_TITLE) and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


def _children(hwnd: int) -> list[tuple[int, str, int, int]]:
    """자식 창들 — `(손잡이, 클래스, 창기준 x, 창기준 y)`."""
    parent = _Rect()
    user32.GetWindowRect(hwnd, ctypes.byref(parent))
    out: list[tuple[int, str, int, int]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(child, _):
        name = ctypes.create_unicode_buffer(128)
        user32.GetClassNameW(child, name, 128)
        rect = _Rect()
        user32.GetWindowRect(child, ctypes.byref(rect))
        out.append((child, name.value, rect.left - parent.left, rect.top - parent.top))
        return True

    user32.EnumChildWindows(hwnd, visit, 0)
    return out


def controls(hwnd: int) -> dict:
    """쓸 칸들을 찾아 준다.

    ⚠️ **손잡이 번호를 박아 두면 안 된다.** 프로그램을 껐다 켜면 번호가 바뀐다.
    클래스와 창 안에서의 자리로 매번 찾는다.

    왼쪽 x≈64 에 Edit 가 셋 있고 위에서부터 접속상태·현재 IP·사용시간이다.
    """
    kids = _children(hwnd)
    listview = next((h for h, cls, _, _ in kids if cls == LIST_CLASS), None)
    edits = sorted(
        [(y, h) for h, cls, x, y in kids if cls == EDIT_CLASS and 40 < x < 90],
        key=lambda item: item[0],
    )
    return {
        "list": listview,
        "status": edits[0][1] if len(edits) > 0 else None,
        "ip": edits[1][1] if len(edits) > 1 else None,
    }


def read_text(control: int | None) -> str:
    """그 칸의 글자. 창에 물어보는 것이라 사람이 PC 를 써도 안전하다."""
    if not control:
        return ""
    try:
        length = user32.SendMessageW(control, 0x000E, 0, 0) + 1  # WM_GETTEXTLENGTH
        buffer = ctypes.create_unicode_buffer(length)
        user32.SendMessageW(control, 0x000D, length, buffer)     # WM_GETTEXT
        return buffer.value.strip()
    except Exception:
        return ""


def window_ip(hwnd: int | None = None) -> str:
    """보나IP 창이 말하는 **현재 IP**."""
    hwnd = hwnd or find_window()
    return read_text(controls(hwnd)["ip"]) if hwnd else ""


def window_status(hwnd: int | None = None) -> str:
    """접속상태 (`- 고정 IP 연결 성공 -` 같은 글)."""
    hwnd = hwnd or find_window()
    return read_text(controls(hwnd)["status"]) if hwnd else ""


def public_ip(timeout: float = 10.0) -> str | None:
    """**밖에서 실제로 보이는 IP.**

    창이 말하는 값과 따로 잰다. 보나IP 는 VPN 이라 PC 전체가 그 IP 로 나가므로
    파이썬에서 재도 브라우저가 보는 것과 같다.
    """
    import urllib.request

    for url in ("https://api.ipify.org?format=json", "https://api.ip.pe.kr/json/"):
        try:
            with urllib.request.urlopen(url, timeout=timeout) as response:
                ip = str(json.loads(response.read().decode("utf-8")).get("ip", "")).strip()
            if ip:
                return ip
        except Exception:
            continue
    return None


# ── 사람이 바꾸고, 프로그램이 지켜본다 ───────────────────
#
# ⚠️ **보나IP 는 자동화를 막는다.** 실측 결과:
#     - 창이 앞에 있는 동안 가짜 마우스 이동이 전부 막힌다 (10번 연속 확인)
#     - 가짜 Tab 키로는 포커스가 안 움직인다
#     - `AttachThreadInput` 이 거부된다
#     - 창에 클릭 메시지를 보내도 무시한다
#   업체 입장에선 당연한 방어다. 뚫으려 들지 않는다.
#
# 대신 **읽기는 전부 된다.** 그래서 사람이 더블클릭 한 번만 하고, 바뀌는 건
# 프로그램이 알아서 알아채고 이어서 간다. IP 가 둘이면 한 바퀴에 한 번이다.

def wait_until_ip(ip: str, log=print, timeout: float = 300.0, quiet: bool = False) -> bool:
    """사람이 보나IP 에서 그 IP 로 바꿀 때까지 **지켜본다.**

    창의 '현재 IP' 와 밖에서 보이는 실제 IP 가 **둘 다** 그 값이 되면 True.
    창만 먼저 바뀌고 터널은 아직인 경우가 있어서 둘을 같이 본다.

    사람을 부르기만 하고 기다리는 자리라, 중간에 다른 걸 건드리지 않는다.
    """
    hwnd = find_window()
    if not hwnd:
        log("  보나IP 창을 찾지 못했습니다. 프로그램이 떠 있는지 보세요")
        return False

    if window_ip(hwnd) == ip and public_ip() == ip:
        log(f"  이미 {ip} 입니다")
        return True

    if not quiet:
        log("     ---------------------------------------------------")
        log(f"     보나IP 에서 {ip} 줄을 더블클릭해 주세요")
        log(f"     지금은 {window_ip(hwnd) or '?'} 입니다. 바뀌면 알아서 이어갑니다")
        log("     ---------------------------------------------------")

    deadline = time.time() + timeout
    told = ""
    while time.time() < deadline:
        time.sleep(2.0)
        shown = window_ip(hwnd)
        if shown and shown != told:
            told = shown
            log(f"     창: {shown} ({window_status(hwnd)})")
        if shown != ip:
            continue
        real = public_ip()
        if real == ip:
            log(f"  바뀌었습니다: {ip}")
            return True
        if real:
            log(f"     창은 {ip} 인데 실제로는 {real} 입니다. 더 기다립니다")

    log(f"  {timeout:.0f}초 동안 {ip} 로 안 바뀌었습니다")
    return False


# ── 관리자 권한이면 직접 바꾼다 ───────────────────────────
#
# 사장님이 찾아낸 길이다(`switch_bona_ip.py`). **관리자 권한으로 띄우면** 목록을
# 읽고 누르는 게 전부 통한다. 권한이 없으면 목록이 0줄로 읽히고 클릭도 걸러진다.
#
# 순서도 중요하다 — **더블클릭이 아니라 "그 줄 체크 → IP변경 버튼"** 이다.
# (사람이 손으로 할 때의 "체크 → Tab 10번 → 스페이스" 와 같은 길이다)

LIST_COL_IP = 0
LIST_COL_STATE = 3      # '사용' / '대기'
STATE_IN_USE = "사용"


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _client_window():
    """pywinauto 로 잡은 보나IP 창. 못 잡으면 None."""
    try:
        from pywinauto import Desktop
    except ImportError:
        return None
    try:
        window = Desktop(backend="win32").window(title_re=r"^보나IP(?:\s*-.*)?$")
        window.wait("ready", timeout=5)
        if window.is_minimized():
            window.restore()
        return window
    except Exception:
        return None


def list_ips(log=print) -> list[tuple[str, str]]:
    """목록을 읽어 `[(IP, 상태), ...]`. **관리자 권한이 있어야 읽힌다.**

    권한이 없으면 0줄로 나온다(오류가 아니라 빈 목록이다 — 그래서 더 위험하다).
    """
    window = _client_window()
    if window is None:
        return []
    try:
        view = window.child_window(class_name=LIST_CLASS).wrapper_object()
        rows = []
        for index in range(view.item_count()):
            rows.append((
                view.get_item(index, LIST_COL_IP).text().strip(),
                view.get_item(index, LIST_COL_STATE).text().strip(),
            ))
        return rows
    except Exception as error:
        log(f"     목록을 읽지 못했습니다 ({type(error).__name__})")
        return []


def drive_switch(ip: str, log=print, timeout: float = 30.0) -> bool:
    """보나IP 를 **직접 몰아서** 그 IP 로 바꾼다 (관리자 권한 필요).

    ⚠️ 클라이언트가 '사용' 이라고 해도 **터널이 아직일 수 있다.** 실측에서 창이
    먼저 바뀌고 실제 IP 는 뒤늦게 따라온 적이 있다. 그래서 '사용' 을 본 뒤에도
    **밖에서 보이는 IP** 가 같아질 때까지 한 번 더 기다린다.
    """
    window = _client_window()
    if window is None:
        log("     보나IP 창을 잡지 못했습니다 (pywinauto)")
        return False

    try:
        view = window.child_window(class_name=LIST_CLASS).wrapper_object()
        addresses = [view.get_item(i, LIST_COL_IP).text().strip() for i in range(view.item_count())]
    except Exception as error:
        log(f"     목록을 읽지 못했습니다 ({type(error).__name__})")
        return False

    if not addresses:
        log("     목록이 비어 있습니다. **관리자 권한으로 띄웠는지** 보세요")
        return False

    matches = [i for i, value in enumerate(addresses) if value == ip]
    if len(matches) != 1:
        log(f"     목록에서 {ip} 를 하나로 못 찾았습니다 (찾은 줄 {len(matches)}개 / 전체 {len(addresses)}줄)")
        return False
    row = matches[0]

    if view.get_item(row, LIST_COL_STATE).text().strip() == STATE_IN_USE:
        log(f"  이미 {ip} 를 쓰고 있습니다")
        return _confirm_real(ip, log)

    buttons = [c for c in window.descendants()
               if c.is_visible() and c.window_text().strip() == "IP변경"]
    if len(buttons) != 1 or not buttons[0].is_enabled():
        log("     'IP변경' 버튼을 찾지 못했거나 눌 수 없는 상태입니다")
        return False

    # ⚠️ **목표 줄 하나만 체크된 상태**를 만든다. 둘이 체크돼 있으면 엉뚱한 데로 간다
    items = [view.get_item(i) for i in range(view.item_count())]
    for index, item in enumerate(items):
        if index != row and item.is_checked():
            item.uncheck()
    if not items[row].is_checked():
        items[row].check()

    checked = [item.text().strip() for item in items if item.is_checked()]
    if checked != [ip]:
        log(f"     체크 상태가 어긋납니다 (지금 체크: {checked}). 누르지 않습니다")
        return False

    log(f"  {ip} 로 바꿉니다 ({row}번 줄 체크 → IP변경)")
    buttons[0].click_input()

    deadline = time.time() + timeout
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            again = [view.get_item(i, LIST_COL_IP).text().strip() for i in range(view.item_count())]
            here = again.index(ip) if ip in again else -1
            if here >= 0 and view.get_item(here, LIST_COL_STATE).text().strip() == STATE_IN_USE:
                return _confirm_real(ip, log)
        except Exception:
            continue

    log(f"     {timeout:.0f}초 안에 '사용' 으로 안 바뀌었습니다")
    return False


def _confirm_real(ip: str, log, timeout: float = 30.0) -> bool:
    """클라이언트 말고 **밖에서 보이는 IP** 로 한 번 더 확인한다."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        real = public_ip()
        if real == ip:
            log(f"  바뀌었습니다: {ip} (실제 확인)")
            return True
        if real:
            log(f"     클라이언트는 {ip} 인데 실제로는 {real} 입니다. 기다립니다")
        time.sleep(2.0)
    log(f"     실제 IP 가 {ip} 가 되지 않았습니다 (지금 {public_ip()})")
    return False


# ── 줄 ↔ IP 대응 ─────────────────────────────────────────
def load_rows() -> dict[str, int]:
    try:
        return {str(k): int(v) for k, v in json.loads(ROWS_FILE.read_text("utf-8")).items()}
    except Exception:
        return {}


def save_rows(rows: dict[str, int]) -> None:
    try:
        ROWS_FILE.write_text(json.dumps(rows, indent=2), encoding="utf-8")
    except Exception:
        pass


def switch_to(ip: str, log=print, timeout: float = 300.0) -> bool:
    """그 IP 로 바꾼다 — **되면 직접, 안 되면 사람에게 부탁하고 지켜본다.**

      1. 관리자 권한 + pywinauto → 목록을 읽고 직접 누른다
      2. 아니면 → 사람이 바꾸는 걸 지켜보다 이어간다
    """
    if is_admin():
        if drive_switch(ip, log):
            return True
        log("     직접 바꾸지 못했습니다. 사람 손으로 부탁드립니다")
    else:
        log("     (관리자 권한으로 띄우면 IP 전환까지 자동으로 합니다)")
    return wait_until_ip(ip, log, timeout)


if __name__ == "__main__":
    import sys

    args = sys.argv[1:]
    if args:
        switch_to(args[0])
    else:
        hwnd = find_window()
        if not hwnd:
            print("보나IP 창을 찾지 못했습니다")
        else:
            print(f"접속상태    : {window_status(hwnd)}")
            print(f"창의 현재 IP: {window_ip(hwnd)}")
            print(f"실제 IP     : {public_ip()}")

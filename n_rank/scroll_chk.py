
from uuid import uuid4
import time
import random
import pyautogui as pg
import math

from contextlib import suppress
from playwright.sync_api import Error as BrowserError
from pygetwindow import PyGetWindowException


def _raise_window(window):
    """작업 창을 복원하고 잠시 맨 위에 표시한 뒤 기존 항상 위 설정을 유지한다."""
    from ctypes import WinDLL, wintypes as wt
    user = WinDLL("user32", use_last_error=True)
    hwnd = wt.HWND(window._hWnd)
    if user.IsIconic(hwnd):
        user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        return
    user.SetWindowPos.argtypes = [wt.HWND, wt.HWND, wt.INT, wt.INT, wt.INT, wt.INT, wt.UINT]
    flags = 0x0001 | 0x0002 | 0x0010 | 0x0200  # 크기·좌표·소유 창 순서 유지
    pinned = user.GetWindowLongW(hwnd, -20) & 0x0008  # WS_EX_TOPMOST
    raised = False
    try:
        if not pinned:
            raised = user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)
        user.BringWindowToTop(hwnd)
        user.SetForegroundWindow(hwnd)
    finally:
        if raised:
            user.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)


def _foreground_browser_window(page, pg):
    """작업 탭을 선택하고 표시 제목으로 정확히 일치하는 창만 활성화한다."""
    if page.is_closed():
        return None
    marker = f"rank-{uuid4().hex}"
    title = page.title()
    try:
        page.bring_to_front()
        page.evaluate("title => { document.title = title; }", marker)
        for attempt in range(20):
            windows = pg.getWindowsWithTitle(marker)
            if len(windows) == 1:
                window = windows[0]
                if not window.isMinimized and window.isActive:
                    if page.evaluate("document.hasFocus() && !document.hidden"):
                        return window
                if attempt % 4 == 0 and marker in window.title:
                    _raise_window(window)
                    page.bring_to_front()
            page.wait_for_timeout(100)
        return None
    finally:
        with suppress(BrowserError):
            page.evaluate("([id, old]) => { if (document.title === id) document.title = old; }",
                          [marker, title])


def scroll_from_center(page, seconds):
    """Scroll the foreground browser using the real desktop pointer and wheel."""
    if isinstance(seconds, list):
        if len(seconds) != 2 or not all(isinstance(value, (int, float)) and math.isfinite(value) for value in seconds):
            raise ValueError("스크롤 범위는 [최소, 최대] 숫자 두 개로 지정하세요.")
        minimum, maximum = seconds
        if not 0 <= minimum <= maximum:
            raise ValueError("스크롤 범위는 0 이상이며 최소 시간이 최대 시간 이하여야 합니다.")
        seconds = random.uniform(minimum, maximum)
    elif not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("스크롤 시간은 0 이상의 초 단위 숫자여야 합니다.")
    

    if seconds == 0:
        return

    end = time.monotonic() + seconds
    window = None
    while time.monotonic() < end:
        if page.is_closed():
            return
        delay = 0.5
        try:
            # 최초 진입 또는 포커스 유실 시 작업 탭과 창을 다시 확인한다.
            reacquire = window is None or window.isMinimized or not window.isActive
            if reacquire:
                window = _foreground_browser_window(page, pg)
            if window is not None and window.isActive and time.monotonic() < end:
                x, y = pg.position()
                if reacquire or not (window.left <= x < window.right and window.top <= y < window.bottom):
                    pg.moveTo(*window.center, duration=0.35)

                # 이동 도중 다른 탭이나 창으로 전환되면 휠 입력을 보내지 않는다.
                x, y = pg.position()
                if (window.left <= x < window.right and window.top <= y < window.bottom
                        and page.evaluate("document.hasFocus() && !document.hidden")
                        and window.isActive and time.monotonic() < end):
                    pg.scroll(-120 * random.randint(1, 3))
                    delay = random.uniform(2, 4)
                else:
                    window = None
        except (PyGetWindowException, OSError, BrowserError):
            # 창 핸들 변경, 탭 이동 등 일시 오류는 남은 시간 안에 재시도한다.
            window = None

        remaining = end - time.monotonic()
        if remaining > 0:
            time.sleep(min(delay, remaining))

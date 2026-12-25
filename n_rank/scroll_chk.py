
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
    try:
        window = _foreground_browser_window(page, pg)
        if window is None or not window.isActive:
            return
        pg.moveTo(*window.center, duration=0.35)
        end = time.monotonic() + seconds
        while (remaining := end - time.monotonic()) > 0:
            x, y = pg.position()
            if not window.isActive or not (window.left <= x < window.right and window.top <= y < window.bottom):
                return
            # On Windows PyAutoGUI passes the raw wheel delta: 120 units per notch.
            pg.scroll(-120 * random.randint(1, 3))
            remaining = end - time.monotonic()
            if remaining > 0:
                page.wait_for_timeout(min(random.uniform(2, 4), remaining) * 1000)
    except (PyGetWindowException, OSError, BrowserError):
        # 창 전환·종료 중의 선택적 스크롤 실패는 검사 결과에 영향을 주지 않는다.
        return

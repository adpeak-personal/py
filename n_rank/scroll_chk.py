
from uuid import uuid4
import time
import random
import pyautogui as pg
import math

def _foreground_browser_window(page, pg):
    marker = f"n_test-{uuid4().hex}"
    title = page.title()
    page.evaluate("title => { document.title = title; }", marker)
    try:
        page.bring_to_front()
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            windows = pg.getWindowsWithTitle(marker)
            if len(windows) == 1:
                window = windows[0]
                if window.isMinimized:
                    window.restore()
                if not window.isActive:
                    try:
                        window.activate()
                    except Exception as error:
                        if not window.isActive:
                            raise RuntimeError("작업 중인 Chrome 창을 앞으로 가져오지 못했습니다.") from error
                if window.isActive:
                    return window
            page.wait_for_timeout(100)
        raise RuntimeError("화면에 표시된 작업 중인 Chrome 창을 찾지 못했습니다.")
    finally:
        page.evaluate("title => { document.title = title; }", title)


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
    window = _foreground_browser_window(page, pg)
    pg.moveTo(*window.center, duration=0.35)
    end = time.monotonic() + seconds
    while (remaining := end - time.monotonic()) > 0:
        x, y = pg.position()
        if not window.isActive or not (window.left <= x < window.right and window.top <= y < window.bottom):
            raise RuntimeError("Chrome 창에서 포커스나 마우스가 벗어나 스크롤을 중지했습니다.")
        # On Windows PyAutoGUI passes the raw wheel delta: 120 units per notch.
        pg.scroll(-120 * random.randint(1, 3))
        remaining = end - time.monotonic()
        if remaining > 0:
            page.wait_for_timeout(min(random.uniform(2, 4), remaining) * 1000)
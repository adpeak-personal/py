"""사람처럼 움직이기 — 진짜 마우스와 키보드로.

Playwright 의 `click()` · `type()` 은 브라우저 안에서 만들어 내는 가짜 사건이다.
페이지 입장에선 커서가 순간이동하고, 글자가 일정한 간격으로 꽂힌다. 여기서는
**운영체제의 실제 마우스를 움직이고 실제 키를 누른다.**

⚠️ **돌아가는 동안 PC 를 쓰면 안 된다.** 마우스가 진짜로 움직이므로 그 사이에
   다른 창을 누르면 클릭이 엉뚱한 곳에 꽂힌다.
⚠️ 급하면 **마우스를 화면 왼쪽 위 모서리로 밀어라.** pyautogui 가 즉시 중단시킨다
   (FAILSAFE). 이 안전장치를 끄지 말 것.

좌표 맞추기가 이 파일의 핵심이다. 브라우저가 알려주는 위치는 **페이지 안의 CSS 픽셀**이고,
마우스는 **화면의 물리 픽셀**로 움직인다. 둘 사이에 세 가지가 끼어 있다.

    화면 좌표 = (창 위치 + 주소창 높이 + 페이지 안 좌표) × 화면 배율

창 위치와 주소창 높이는 브라우저에게 물어보고(`window.screenX` 등), 배율은
`devicePixelRatio` 로 받는다. **배율을 빼먹으면 125% 화면에서 전부 어긋난다.**
"""
from __future__ import annotations

import random
import time

import pyautogui
import pygetwindow
from playwright.sync_api import Page

# 사람이 버튼을 정가운데로 누르지는 않는다. 칸 안쪽에서 조금 흩어 놓는다
JITTER = 0.28
# 마우스가 목적지까지 가는 데 걸리는 시간
MOVE_SECONDS = (0.45, 1.15)

pyautogui.FAILSAFE = True
# pyautogui 가 동작마다 끼워 넣는 기본 쉼. 우리가 직접 쉬므로 0 으로 둔다
pyautogui.PAUSE = 0


def rest(low: float = 1.0, high: float = 2.0) -> float:
    """저마다 다른 시간을 쉰다 (초, 소수점)."""
    seconds = random.uniform(low, high)
    time.sleep(seconds)
    return seconds


def _frame_offset(page: Page) -> tuple[float, float, float]:
    """창 왼쪽 위 좌표와 화면 배율.

    `outerHeight - innerHeight` 가 주소창·탭바의 높이다. 가로쪽 테두리는
    요즘 크롬에서 0 이지만 계산에 넣어 둔다.
    """
    data = page.evaluate(
        """() => ({
            x: window.screenX,
            y: window.screenY,
            chromeY: window.outerHeight - window.innerHeight,
            chromeX: (window.outerWidth - window.innerWidth) / 2,
            dpr: window.devicePixelRatio || 1,
        })"""
    )
    return (
        float(data["x"]) + float(data["chromeX"]),
        float(data["y"]) + float(data["chromeY"]),
        float(data["dpr"]),
    )


#: 이 PC 에서 가짜 마우스 입력이 통하는지 (한 번만 재고 기억한다)
_MOUSE_OK: bool | None = None


def mouse_works(log=print) -> bool:
    """**가짜 마우스가 이 PC 에서 통하는지.** 한 번 재고 기억한다.

    ⚠️ 보안 프로그램(nProtect·AhnLab 같은 금융 보안 묶음)이 깔린 PC 에서는
    가짜 입력이 통째로 막힌다. 그런데 pyautogui 는 **막혀도 예외를 안 낸다** —
    조용히 아무 일도 안 하고 끝난다. 그래서 전에는 "눌렀다" 고 믿고 넘어갔고,
    실제로는 아무것도 안 눌렸다. 그게 탭이 안 열리고 글이 안 써지던 원인이다.

    커서를 **지금 자리 그대로** 한 번 옮겨 보고 성공 여부로 가린다. 사람 눈에는
    아무 일도 일어나지 않는다.
    """
    global _MOUSE_OK
    if _MOUSE_OK is not None:
        return _MOUSE_OK
    try:
        import ctypes
        import ctypes.wintypes as wintypes

        user32 = ctypes.windll.user32
        spot = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(spot))
        # ⚠️ **같은 자리로 옮기면 막힌 PC 에서도 성공한다.** 진짜로 1픽셀 옮겨 봐야
        #    가린다. 사람 눈에는 안 보이고, 바로 제자리로 되돌린다.
        step = 1 if spot.x < user32.GetSystemMetrics(0) - 2 else -1
        user32.SetCursorPos(spot.x + step, spot.y)
        landed = wintypes.POINT()
        user32.GetCursorPos(ctypes.byref(landed))
        _MOUSE_OK = landed.x == spot.x + step
        user32.SetCursorPos(spot.x, spot.y)
    except Exception:
        _MOUSE_OK = False

    if not _MOUSE_OK:
        log("     ※ 이 PC 는 가짜 마우스 입력이 막혀 있습니다 (보안 프로그램)."
            " 브라우저 자체 클릭으로 돕니다")
    return _MOUSE_OK



def click_locator(page: Page, element, label: str = "", log=print, timeout: int = 10_000) -> bool:
    """**찾아 둔 자리(locator)** 까지 마우스를 부드럽게 옮기고 누른다.

    칸을 못 찾거나 화면 밖이면 False 를 돌려준다 — 그때는 부르는 쪽이
    평범한 클릭으로 돌아가면 된다. 엉뚱한 곳을 누르는 것보다 낫다.

    iframe 안의 요소(글쓰기 편집기가 `mainFrame` 안에 있다)나 글자로 골라낸 자리를
    누를 때 쓴다. `page` 는 **맨 위 창**이어야 한다 — 창 위치·배율을 거기서 재기 때문이다.
    Playwright 가 주는 `bounding_box` 는 iframe 안의 요소라도 맨 위 창 기준이라 그대로 맞는다.
    """
    label = label or "(이름 없음)"
    # 막힌 PC 면 **바로 물러난다.** 그래야 부르는 쪽이 곧장 브라우저 클릭으로 간다
    if not mouse_works(log):
        return False
    try:
        element.wait_for(state="visible", timeout=timeout)
        element.scroll_into_view_if_needed()
        box = element.bounding_box()
    except Exception as error:
        log(f"     칸을 찾지 못했습니다 ({label}): {type(error).__name__}")
        return False
    if not box:
        log(f"     칸이 화면에 없습니다 ({label})")
        return False

    off_x, off_y, dpr = _frame_offset(page)

    # 칸 가운데를 기준으로 조금 흩어 놓는다 (늘 정가운데를 누르지 않게)
    cx = box["x"] + box["width"] / 2 + random.uniform(-1, 1) * box["width"] * JITTER
    cy = box["y"] + box["height"] / 2 + random.uniform(-1, 1) * box["height"] * JITTER

    screen_x = (off_x + cx) * dpr
    screen_y = (off_y + cy) * dpr

    width, height = pyautogui.size()
    if not (0 <= screen_x < width and 0 <= screen_y < height):
        log(f"     계산한 자리가 화면 밖입니다 ({screen_x:.0f}, {screen_y:.0f})")
        return False

    pyautogui.moveTo(
        screen_x,
        screen_y,
        duration=random.uniform(*MOVE_SECONDS),
        tween=pyautogui.easeInOutQuad,  # 출발·도착에서 느려지는 움직임
    )
    # ⚠️ **옮겨졌는지 확인한다.** pyautogui 는 막혀도 조용히 성공한 척한다
    landed = pyautogui.position()
    if abs(landed[0] - screen_x) > 3 or abs(landed[1] - screen_y) > 3:
        log(f"     마우스가 안 움직였습니다 ({landed} ≠ 목표). 브라우저 클릭으로 갑니다")
        return False

    time.sleep(random.uniform(0.15, 0.45))  # 누르기 전 멈칫
    pyautogui.click()
    rest(0.3, 0.9)
    return True


def focus_window(page: Page) -> None:
    """그 창을 맨 앞으로. **마우스를 움직이기 전에 반드시 부른다.**

    ⚠️ `page.bring_to_front()` 만으로는 모자라다 — 그건 크로미움 **안에서 탭만** 올린다.
    다른 프로그램 창이 앞에 있으면 클릭이 그쪽에 꽂힌다. 운영체제에게도 시켜야 한다.
    """
    try:
        page.bring_to_front()
    except Exception:
        pass

    # 창 제목은 "<페이지 제목> - Chromium" 꼴이다. 제목 앞부분으로 찾는다
    try:
        title = (page.title() or "").strip()
        for window in pygetwindow.getAllWindows():
            if title and title[:30] in window.title:
                if window.isMinimized:
                    window.restore()
                window.activate()
                break
    except Exception:
        # 창을 못 찾아도 멈추지 않는다 — 좌표가 화면 밖이면 어차피 클릭을 안 한다
        pass
    rest(0.5, 1.1)


def call_human() -> None:
    """사람을 부른다. 창을 보고 있지 않을 때 쓰라고 소리를 낸다."""
    try:
        import winsound

        for _ in range(3):
            winsound.Beep(1600, 400)
    except Exception:
        pass

"""이 PC 에서 **보나IP 를 프로그램으로 몰 수 있는지** 30초 만에 가린다.

사무실 PC 에서는 막혔다. 은행 보안 프로그램(nProtect·Veraport·Delfino) 때문인지
보나IP 자체의 매크로 방지 때문인지 가리지 못했다. 보안 프로그램이 없는 노트북에서
이걸 돌리면 답이 나온다.

    .venv\\Scripts\\python.exe bona_check.py

⚠️ **돌리는 동안 키보드·마우스에서 손을 떼세요.** 10초 세고 시작합니다.
   사람이 같이 쓰면 결과가 전부 흐려집니다 (사무실에서 그것 때문에 한참 헤맸다).

⚠️ **IP 를 바꾸지 않습니다.** 누르는 건 목록의 **지금 쓰고 있는 줄**이라, 눌려도
   바뀌는 게 없다. 클릭이 전달됐는지는 **창이 앞으로 왔는지**로 가린다 —
   진짜 클릭이면 창이 무조건 앞으로 온다.
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wintypes
import time

import bona

user32 = ctypes.windll.user32


class _GuiInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hwndActive", wintypes.HWND), ("hwndFocus", wintypes.HWND),
                ("hwndCapture", wintypes.HWND), ("hwndMenuOwner", wintypes.HWND),
                ("hwndMoveSize", wintypes.HWND), ("hwndCaret", wintypes.HWND),
                ("rcCaret", bona._Rect)]


def _title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value[:40]


def _cursor() -> tuple[int, int]:
    point = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(point))
    return point.x, point.y


def _focus(hwnd: int) -> str | None:
    thread = user32.GetWindowThreadProcessId(hwnd, None)
    info = _GuiInfo()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetGUIThreadInfo(thread, ctypes.byref(info)) or not info.hwndFocus:
        return None
    name = ctypes.create_unicode_buffer(64)
    user32.GetClassNameW(info.hwndFocus, name, 64)
    text = ctypes.create_unicode_buffer(40)
    user32.GetWindowTextW(info.hwndFocus, text, 40)
    return f"{name.value} {text.value[:14]}".strip()


def main() -> int:
    hwnd = bona.find_window()
    if not hwnd:
        print("보나IP 창을 찾지 못했습니다. 프로그램을 켜고 다시 돌려주세요.")
        return 1

    print("손 떼세요. 10초 뒤 시작합니다...", flush=True)
    for left in range(10, 0, -1):
        print(f"  {left}", end=" ", flush=True)
        time.sleep(1)
    print("\n")

    result: dict[str, bool] = {}

    # ── 1. 읽기 ──────────────────────────────────────────
    shown, real = bona.window_ip(hwnd), bona.public_ip()
    result["읽기"] = bool(shown)
    print(f"[1] 창 읽기        : {'된다' if shown else '안 된다'}"
          f"  (창 {shown or '?'} / 실제 {real or '?'})")

    # ── 2. 창을 앞으로 ───────────────────────────────────
    print(f"    지금 앞에 있는 창: {_title(user32.GetForegroundWindow())}")
    user32.SetForegroundWindow(hwnd)
    time.sleep(1.2)
    result["앞으로"] = user32.GetForegroundWindow() == hwnd
    print(f"[2] 창 앞으로 올리기: {'된다' if result['앞으로'] else '안 된다'}"
          f"  (지금 앞: {_title(user32.GetForegroundWindow())})")

    # ── 3. 커서 옮기기 ───────────────────────────────────
    rect = bona._Rect()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    spot = (rect.left + 70, rect.top + 159)  # 0번 줄 (지금 쓰는 줄 — 눌러도 안 바뀐다)
    user32.SetCursorPos(*spot)
    time.sleep(0.4)
    result["커서"] = _cursor() == spot
    print(f"[3] 커서 옮기기    : {'된다' if result['커서'] else '안 된다'}"
          f"  (목표 {spot} → 실제 {_cursor()})")

    # ── 4. 클릭이 전달되나 ───────────────────────────────
    # 진짜 클릭이면 **창이 앞으로 온다.** 그걸로 가린다 (IP 는 안 건드린다)
    if result["커서"]:
        other = user32.GetDesktopWindow()
        user32.ShowWindow(hwnd, 9)
        time.sleep(0.3)
        was_front = user32.GetForegroundWindow() == hwnd
        if was_front:
            print("    (창이 이미 앞이라 클릭 판정이 흐려집니다. 다른 창을 눌러 두고 다시 돌려주세요)")
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.06)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(1.0)
        result["클릭"] = user32.GetForegroundWindow() == hwnd and not was_front
        print(f"[4] 클릭 전달      : {'된다' if result['클릭'] else '안 된다'}"
              f"  (누른 뒤 앞: {_title(user32.GetForegroundWindow())})")
    else:
        result["클릭"] = False
        print("[4] 클릭 전달      : 못 쟀다 (커서가 안 움직여서)")

    # ── 5. 키가 전달되나 ─────────────────────────────────
    if user32.GetForegroundWindow() == hwnd:
        import pyautogui

        before = _focus(hwnd)
        for _ in range(3):
            pyautogui.press("tab")
            time.sleep(0.35)
        after = _focus(hwnd)
        result["키"] = before != after
        print(f"[5] 키 전달        : {'된다' if result['키'] else '안 된다'}"
              f"  (포커스 {before} → {after})")
    else:
        result["키"] = False
        print("[5] 키 전달        : 못 쟀다 (창이 앞에 없어서)")

    # ── 판정 ─────────────────────────────────────────────
    print("\n── 판정 ──")
    if result["클릭"] or result["키"]:
        print("  이 PC 에서는 **프로그램으로 몰 수 있습니다.**")
        print("  bona.py 에 누르는 기능을 넣으면 됩니다. 알려주세요.")
    elif not result["읽기"]:
        print("  창을 읽지도 못합니다. 보나IP 가 떠 있는지, 창이 최소화돼 있지 않은지 보세요.")
    else:
        print("  이 PC 에서도 **막혀 있습니다.** 읽기는 되니 지금 방식(사람이 더블클릭,")
        print("  프로그램이 알아채고 이어가기)을 그대로 쓰시면 됩니다.")
        if not result["앞으로"]:
            print("  ※ 창을 앞으로 못 올린 탓일 수도 있습니다. 보나IP 창을 한 번 누르고")
            print("    (다른 창은 건드리지 말고) 다시 돌려 보세요.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

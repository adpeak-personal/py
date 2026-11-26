"""블로그 작업기 — **여기서 시작한다.**

    .venv\\Scripts\\python.exe  run.py     (터미널도 같이 보고 싶을 때)
    .venv\\Scripts\\pythonw.exe run.py     (검은 창 없이)

창이 하나 뜨고, 거기서 버튼으로 다 한다 — 프로필 고르기, 로그인, 시험 글 쓰기,
삭제 처리, IP 확인. 옵션을 외울 필요가 없다.

터미널에서 옵션을 직접 주고 싶으면 `run_login.py` 를 그대로 쓰면 된다
(`run_login.py test-office1 --test-write`). 하는 일은 똑같다.

⚠️ **작업이 도는 동안 PC 를 쓰면 안 된다.** 진짜 마우스가 움직인다.
   급하면 마우스를 화면 **왼쪽 위 모서리**로 밀면 즉시 멈춘다(pyautogui 안전장치).
"""
from __future__ import annotations

import sys
import tkinter as tk

# 윈도우 콘솔은 cp949 다. 한글이 섞인 줄에서 터지지 않게 미리 막아 둔다
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from gui import App


def main() -> int:
    root = tk.Tk()
    App(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

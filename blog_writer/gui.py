"""블로그 작업기 — 간단한 화면.

**시작**을 누르면 5분마다 찍고를 확인해, 승인된('작성 대기') 원고가 있으면 알아서 쓴다.
**로그인**은 어드민에서 로그인 상태가 '필요' 인 프로필만 차례로 열어 사람이 로그인하게 한다.
무엇을 언제 할지는 `watch.py`, 작업은 `run_login.py` 가 한다. 여기서는 **버튼과 로그 상자만**
맡는다. 작업 코드가 화면을 모르게 두려고, `run_login` 의 `say`/`ask`/`stop_flag` 고리에
이 창의 것을 끼워 넣는 방식이다.

IP 확인처럼 가끔 쓰는 것은 명령줄에 남아 있다 (README).

⚠️ **작업이 도는 동안 PC 를 쓰면 안 된다.** 진짜 마우스가 움직인다.
   급하면 마우스를 화면 **왼쪽 위 모서리**로 밀면 즉시 멈춘다(pyautogui 안전장치).
"""
from __future__ import annotations

import queue
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext

import run_login
from watch import Watcher


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        root.title("블로그 작업기")
        root.geometry("760x480")
        root.minsize(520, 360)

        # 워커 스레드 → 큐 → 화면 스레드. tkinter 는 다른 스레드에서 못 건드린다
        self.lines: "queue.Queue[str]" = queue.Queue()
        self.states: "queue.Queue[str]" = queue.Queue()
        self.stop = threading.Event()
        self.worker: threading.Thread | None = None
        # 사람에게 물을 때 쓰는 자리 (워커가 걸어 두고 기다린다)
        self.answered = threading.Event()

        bar = tk.Frame(root)
        bar.pack(fill="x", padx=10, pady=(10, 0))
        self.start_btn = tk.Button(bar, text="시작", width=14, command=self.start)
        self.start_btn.pack(side="left")
        self.login_btn = tk.Button(bar, text="로그인", width=10, command=self.login)
        self.login_btn.pack(side="left", padx=(8, 0))
        self.stop_btn = tk.Button(bar, text="중지", width=10, command=self.ask_stop, state="disabled")
        self.stop_btn.pack(side="left", padx=(8, 0))
        self.status = tk.Label(bar, text="멈춤", anchor="w", fg="#666")
        self.status.pack(side="left", padx=(12, 0))

        self.log_box = scrolledtext.ScrolledText(root, state="disabled", height=20, font=("Consolas", 9))
        self.log_box.pack(fill="both", expand=True, padx=10, pady=10)

        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.after(100, self.drain)
        self.log("시작을 누르면 5분마다 찍고를 확인해, 작성 대기 원고가 있으면 알아서 씁니다.")
        self.log("로그인을 누르면 찍고에서 로그인 상태가 '필요' 인 프로필만 차례로 엽니다.")
        self.warn_admin()

    def warn_admin(self) -> None:
        """권한이 없으면 보나IP 를 못 눌러 자동으로 돌지 못한다. 켤 때 알려 준다."""
        try:
            import bona

            if not bona.is_admin():
                self.log("!! 관리자 권한이 아닙니다. 보나IP 로그인과 IP 변경을 직접 하셔야 합니다.")
                self.log("   창을 닫고 '블로그 작업기.bat' 를 우클릭해 관리자 권한으로 실행해 주세요.")
        except Exception:
            pass

    # ── 로그 ───────────────────────────────────────────
    def log(self, line: str = "") -> None:
        """어느 스레드에서 불러도 된다 — 큐에만 넣는다.

        ⚠️ **파일에도 같이 남긴다.** 이 창이 `run_login.say` 를 자기 것으로 바꿔
        끼우기 때문에, 여기서 안 적으면 기록이 통째로 빈다.
        """
        self.lines.put(str(line))
        run_login.record(str(line))

    def drain(self) -> None:
        while not self.lines.empty():
            self.log_box.configure(state="normal")
            self.log_box.insert("end", self.lines.get_nowait() + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")
        while not self.states.empty():
            text = self.states.get_nowait()
            if not self.stop.is_set():
                self.status.configure(text=text, fg="#c2410c" if "작업" in text else "#666")

        if self.worker and not self.worker.is_alive():
            self.worker = None
            self.start_btn.configure(state="normal")
            self.login_btn.configure(state="normal")
            self.stop_btn.configure(state="disabled")
            self.status.configure(text="멈춤", fg="#666")
        self.root.after(100, self.drain)

    # ── 사람에게 묻기 ──────────────────────────────────
    def ask(self, prompt: str = "") -> str:
        """워커가 부른다. 창은 화면 스레드에서 띄우고, 워커는 답이 올 때까지 기다린다."""
        self.answered.clear()
        self.root.after(0, lambda: self._show_ask(prompt))
        # 중지를 눌러도 빠져나오게 둘 다 본다
        while not self.answered.wait(0.2):
            if self.stop.is_set():
                return "q"
        return ""

    def _show_ask(self, prompt: str) -> None:
        self.root.bell()  # 자동으로 도니까 화면을 안 보고 있을 수 있다
        # 크롬 뒤에 숨지 않게 한 번 앞으로 꺼낸다. 계속 위에 두면 크롬에서 로그인할 때 가린다
        self.root.deiconify()
        self.root.attributes("-topmost", True)
        self.root.update_idletasks()
        self.root.attributes("-topmost", False)
        messagebox.showinfo("확인이 필요합니다", prompt or "확인을 마쳤으면 확인을 누르세요.")
        self.answered.set()

    # ── 돌리기 ─────────────────────────────────────────
    def start(self) -> None:
        self._launch(lambda: Watcher(self.states.put).loop())

    def login(self) -> None:
        self._launch(lambda: run_login.run(keep=False, login_only=True), "로그인 작업 중…")

    def _launch(self, job, status: str = "") -> None:
        """일 하나를 워커에서 돌린다. 크롬과 마우스가 하나뿐이라 동시에 둘은 안 된다."""
        if self.worker:
            return
        self.stop.clear()
        if status:
            self.states.put(status)
        self.start_btn.configure(state="disabled")
        self.login_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")

        def work() -> None:
            # 작업기의 고리를 이 창의 것으로 바꿔 끼운다
            run_login.say = self.log
            run_login.ask = self.ask
            run_login.stop_flag = self.stop
            try:
                job()
            except Exception as error:
                self.log(f"멈췄습니다. {type(error).__name__}: {error}")

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def ask_stop(self) -> None:
        self.stop.set()
        self.answered.set()  # 묻는 창에서 기다리고 있었다면 같이 풀어 준다
        self.status.configure(text="중지하는 중… (하던 것 하나는 끝냅니다)", fg="#666")

    def on_close(self) -> None:
        if self.worker:
            if not messagebox.askokcancel("닫기", "작업이 돌고 있습니다. 그래도 닫을까요?"):
                return
            self.stop.set()
            self.answered.set()
        self.root.destroy()


if __name__ == "__main__":
    # 여기서도 띄울 수 있지만, 들어오는 문은 `run.py` 하나로 둔다
    root = tk.Tk()
    App(root)
    root.mainloop()

"""Desktop controls for the Naver rank worker."""

from functools import partial
import queue
import threading
import tkinter as tk
from tkinter import scrolledtext, ttk, messagebox
from rank_tether import Tether, public_ip

from playwright.sync_api import sync_playwright

from rank_client import Settings, Zzikko
from rank_runner import pause_at_search_entry, watch_queue


class RankWindow:
    def __init__(self, root, *, max_jobs=None):
        self.max_jobs = max_jobs
        self.root = root
        self.worker = None
        self.stop_event = threading.Event()
        self.messages = queue.SimpleQueue()
        self.closing = False

        root.title("네이버 순위 검사")
        root.geometry("620x400")
        root.minsize(400, 250)
        root.protocol("WM_DELETE_WINDOW", self.close)

        content = ttk.Frame(root, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="네이버 순위 검사", font=("맑은 고딕", 16, "bold")).pack(anchor="w")

        controls = ttk.Frame(content)
        controls.pack(fill="x", pady=12)
        self.start_button = ttk.Button(controls, text="시작", command=self.start)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(controls, text="중지", state="disabled", command=self.stop)
        self.stop_button.pack(side="left", padx=(8, 0))
        self.pause_each_device = tk.BooleanVar(value=False)
        ttk.Checkbutton(controls, text="검색 결과 진입 후 추가 확인", variable=self.pause_each_device).pack(side="left", padx=(8, 0))
        self.status = tk.StringVar(value="중지됨")
        ttk.Label(controls, textvariable=self.status).pack(side="right")

        self.use_tether = tk.BooleanVar(value=False)
        self.tether_box = ttk.Checkbutton(content, text="IP 변경 · 갤럭시 USB 테더링 (키워드마다)", variable=self.use_tether)
        self.tether_box.pack(anchor="w", pady=(0, 8))
        self.log = scrolledtext.ScrolledText(content, height=10, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True)
        root.after(100, self.refresh)

    def start(self):
        if self.worker is not None:
            return
        tether = self.use_tether.get()
        if tether and not messagebox.askokcancel("USB 테더링 확인",
                "키워드마다 비행기 모드를 켰다 끕니다. 통화와 PC 인터넷, 원격 접속이 끊길 수 있습니다.\n"
                "api.ipify.org로 공인 IPv4를 확인합니다. USB 연결을 유지하세요. 계속할까요?"):
            return
        self.tether_box.configure(state="disabled")
        self.stop_event.clear()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.set("실행 중")
        self.messages.put("작업기를 시작합니다.")
        on_entry = pause_at_search_entry if self.pause_each_device.get() else None
        self.worker = threading.Thread(target=self.run, args=(on_entry, tether))
        self.worker.start()

    def log_ip(self, device="서버 연결"):
        try:
            message = f"현재 공인 IPv4: {public_ip()}"
        except (OSError, ValueError):
            message = "현재 공인 IPv4 조회 실패"
        self.messages.put(f"[{device}] {message}")
        return message

    def confirm_browser(self, device):
        import pyautogui as pg

        if self.stop_event.is_set():
            raise RuntimeError("중지 요청으로 브라우저 실행을 취소했습니다.")
        message = self.log_ip(device)
        pg.alert(f"{message}\n\n확인을 누르면 {device} Chrome을 실행합니다.",
                 title=f"네이버 순위 검사 · {device} 실행 전")
        if self.stop_event.is_set():
            raise RuntimeError("중지 요청으로 브라우저 실행을 취소했습니다.")

    def run(self, on_entry, use_tether):
        try:
            tether = Tether(self.messages.put, self.stop_event) if use_tether else None
            settings = Settings.load()
            client = Zzikko(settings)
            with client.session, sync_playwright() as playwright:
                client.login()
                if self.stop_event.is_set():
                    return
                launch_browser = partial(playwright.chromium.launch, channel="chrome", headless=False)
                self.log_ip()
                self.messages.put("서버 연결 완료. 검사 작업을 기다리는 중입니다.")
                watch_queue(
                    launch_browser, settings.api_base, client.session, None, client.login,
                    stop=self.stop_event, say=self.messages.put, on_entry=on_entry, tether=tether, max_jobs=self.max_jobs, log_ip=self.confirm_browser,
                )
        except Exception as error:
            self.messages.put(f"작업기 오류: {error}")

    def stop(self):
        self.stop_event.set()
        self.stop_button.configure(state="disabled")
        self.status.set("중지 요청됨")
        self.messages.put("진행 중인 검사를 마치면 중지합니다.")

    def close(self):
        if self.worker is None:
            self.root.destroy()
        else:
            self.closing = True
            self.stop()

    def refresh(self):
        while not self.messages.empty():
            self.log.configure(state="normal")
            self.log.insert("end", self.messages.get() + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")
        if self.worker is not None and not self.worker.is_alive():
            self.worker = None
            if self.closing:
                self.root.destroy()
                return
            self.tether_box.configure(state="normal")
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.status.set("중지됨")
        self.root.after(100, self.refresh)


if __name__ == "__main__":
    root = tk.Tk()
    RankWindow(root)
    root.mainloop()

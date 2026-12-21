"""Desktop controls for the Naver rank worker."""

import queue
import threading
import tkinter as tk
from tkinter import scrolledtext, ttk

from playwright.sync_api import sync_playwright

from blog_writer.config import Settings
from blog_writer.zzikko import Zzikko
from rank_runner import pause_at_search_entry, watch_queue


class RankWindow:
    def __init__(self, root):
        self.root = root
        self.worker = None
        self.stop_event = threading.Event()
        self.messages = queue.SimpleQueue()
        self.closing = False

        root.title("네이버 순위 검사")
        root.geometry("570x340")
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
        self.pause_each_device = tk.BooleanVar(value=True)
        ttk.Checkbutton(controls, text="PC·모바일 진입 시 확인", variable=self.pause_each_device).pack(side="left", padx=(8, 0))
        self.status = tk.StringVar(value="중지됨")
        ttk.Label(controls, textvariable=self.status).pack(side="right")

        self.log = scrolledtext.ScrolledText(content, height=10, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True)
        root.after(100, self.refresh)

    def start(self):
        if self.worker is not None:
            return
        self.stop_event.clear()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.set("실행 중")
        self.messages.put("작업기를 시작합니다.")
        on_entry = pause_at_search_entry if self.pause_each_device.get() else None
        self.worker = threading.Thread(target=self.run, args=(on_entry,))
        self.worker.start()

    def run(self, on_entry):
        try:
            settings = Settings.load()
            client = Zzikko(settings)
            with client.session, sync_playwright() as playwright:
                client.login()
                if self.stop_event.is_set():
                    return
                with playwright.chromium.launch(channel="chrome", headless=False) as browser:
                    standby = browser.new_page()
                    standby.set_content(
                        '<title>네이버 순위 검사</title><p>서버에서 새 검사 작업을 기다리는 중입니다.</p>'
                    )
                    self.messages.put("서버 연결 완료. 검사 작업을 기다리는 중입니다.")
                    watch_queue(
                        browser, settings.api_base, client.session, "Galaxy S24", client.login,
                        stop=self.stop_event, say=self.messages.put, on_entry=on_entry,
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
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.status.set("중지됨")
        self.root.after(100, self.refresh)


if __name__ == "__main__":
    root = tk.Tk()
    RankWindow(root)
    root.mainloop()

"""Desktop controls for the Naver home page test."""

from functools import partial
import queue
import threading
import tkinter as tk
from tkinter import scrolledtext, ttk

from playwright.sync_api import sync_playwright

if __package__:
    from .rank_runner import watch_queue
else:
    from rank_runner import watch_queue


def batch_range(low, high):
    try:
        if not low.strip().isdecimal() or not high.strip().isdecimal():
            raise ValueError
        low, high = int(low), int(high)
    except ValueError:
        raise ValueError("최소와 최대에 1 이상의 정수를 입력하세요.") from None
    if low < 1 or high < 1:
        raise ValueError("키워드 수는 1개 이상이어야 합니다.")
    if low > high:
        raise ValueError("최소 개수는 최대 개수보다 클 수 없습니다.")
    return low, high


class RankWindow:
    def __init__(self, root, *, max_jobs=None):
        self.root = root
        self.max_jobs = max_jobs
        self.worker = None
        self.stop_event = threading.Event()
        self.messages = queue.SimpleQueue()
        self.closing = False
        self.device = tk.StringVar(value="PC")
        self.status = tk.StringVar(value="중지됨")
        root.title("네이버 메인 테스트")
        root.geometry("550x330")
        root.protocol("WM_DELETE_WINDOW", self.close)

        content = ttk.Frame(root, padding=16)
        content.pack(fill="both", expand=True)
        ttk.Label(content, text="네이버 메인 테스트", font=("맑은 고딕", 16, "bold")).pack(anchor="w")
        controls = ttk.Frame(content)
        controls.pack(fill="x", pady=12)
        self.device_box = ttk.Combobox(controls, textvariable=self.device, values=("PC", "모바일"), state="readonly", width=8)
        self.device_box.pack(side="left")
        self.start_button = ttk.Button(controls, text="시작", command=self.start)
        self.start_button.pack(side="left", padx=8)
        self.stop_button = ttk.Button(controls, text="중지", state="disabled", command=self.stop)
        self.stop_button.pack(side="left")
        ttk.Label(controls, textvariable=self.status).pack(side="right")
        self.log = scrolledtext.ScrolledText(content, height=8, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True)
        root.after(100, self.refresh)

    def start(self):
        if self.worker is not None:
            return
        self.stop_event.clear()
        self.device_box.configure(state="disabled")
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.set("실행 중")
        self.selected_device = self.device.get()
        self.worker = threading.Thread(target=self.run, args=(False, (1, 1)))
        self.worker.start()

    def log_ip(self, device="서버 연결"):
        return "공인 IP를 조회하지 않습니다."

    def run(self, use_tether, limits):
        try:
            with sync_playwright() as playwright:
                launch = partial(playwright.chromium.launch, channel="chrome", headless=False)
                watch_queue(launch, None, None, getattr(self, "selected_device", "PC"),
                            stop=self.stop_event, say=self.messages.put, max_jobs=self.max_jobs)
        except Exception as error:
            self.messages.put(f"브라우저 오류: {error}")

    def stop(self):
        self.stop_event.set()
        self.stop_button.configure(state="disabled")
        self.status.set("중지 중")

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
            self.device_box.configure(state="readonly")
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.status.set("중지됨")
        self.root.after(100, self.refresh)


if __name__ == "__main__":
    root = tk.Tk()
    RankWindow(root)
    root.mainloop()

"""Desktop controls for the Naver rank worker."""

from functools import partial
import queue
import threading
import tkinter as tk
from tkinter import scrolledtext, ttk, messagebox
from rank_tether import Tether, public_ip

from playwright.sync_api import Error as BrowserError, sync_playwright
from pyautogui import FailSafeException

from rank_client import Settings, Zzikko, ZzikkoError
from rank_runner import confirm_browser, retry_connection, watch_queue


# 시작 전에 키워드 수 범위를 검사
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


RESTART_SECONDS = 30


class BrowserLaunchFailed(Exception):
    pass


# Chrome을 열지 못하면 배정된 작업을 계속 실패 처리하지 않고 Playwright부터 다시 시작한다.
def open_chrome(playwright, **options):
    try:
        return playwright.chromium.launch(channel="chrome", headless=False, **options)
    except BrowserError as error:
        raise BrowserLaunchFailed(str(error).splitlines()[0][:200]) from error


class RankWindow:
    def __init__(self, root, *, max_jobs=None):
        self.max_jobs = max_jobs
        self.root = root
        self.worker = None
        self.stop_event = threading.Event()
        self.messages = queue.SimpleQueue()
        self.closing = False

        root.title("네이버 순위 검사")
        root.geometry("620x450")
        root.minsize(420, 310)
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
        self.status = tk.StringVar(value="중지됨")
        ttk.Label(controls, textvariable=self.status).pack(side="right")

        batch = ttk.Frame(content)
        batch.pack(fill="x", pady=(0, 10))
        ttk.Label(batch, text="브라우저당 키워드 수").pack(side="left")
        self.batch_fields = []
        for label in ("최소", "최대"):
            ttk.Label(batch, text=label).pack(side="left", padx=(12, 4))
            field = ttk.Entry(batch, width=5, justify="center")
            field.insert(0, "1")
            field.pack(side="left")
            ttk.Label(batch, text="개").pack(side="left", padx=3)
            self.batch_fields.append(field)

        self.use_tether = tk.BooleanVar(value=False)
        self.tether_box = ttk.Checkbutton(content, text="IP 변경 · 갤럭시 USB 테더링 (묶음 시작 시)", variable=self.use_tether)
        self.tether_box.pack(anchor="w", pady=(0, 8))
        self.log = scrolledtext.ScrolledText(content, height=10, wrap="word", state="disabled")
        self.log.pack(fill="both", expand=True)
        root.after(100, self.refresh)

    def start(self):
        if self.worker is not None:
            return
        try:
            limits = batch_range(*(field.get() for field in self.batch_fields))
        except ValueError as error:
            messagebox.showerror("키워드 수 확인", str(error), parent=self.root)
            return
        tether = self.use_tether.get()
        if tether and not messagebox.askokcancel("USB 테더링 확인",
                "묶음 시작 시 비행기 모드를 켰다 끕니다. 통화와 PC 인터넷, 원격 접속이 끊길 수 있습니다.\n"
                "api.ipify.org로 공인 IPv4를 확인합니다. USB 연결을 유지하세요. 계속할까요?"):
            return
        for field in self.batch_fields:
            field.configure(state="disabled")
        self.tether_box.configure(state="disabled")
        self.stop_event.clear()
        self.start_button.configure(state="disabled")
        self.stop_button.configure(state="normal")
        self.status.set("실행 중")
        self.messages.put(f"작업기를 시작합니다. 브라우저당 {limits[0]}~{limits[1]}개")
        self.worker = threading.Thread(target=self.run, args=(tether, limits))
        self.worker.start()

    def log_ip(self, device="서버 연결"):
        try:
            message = f"현재 공인 IPv4: {public_ip()}"
        except (OSError, ValueError):
            message = "현재 공인 IPv4 조회 실패"
        self.messages.put(f"[{device}] {message}")
        return message

    def run(self, use_tether, limits):
        try:
            tether = Tether(self.messages.put, self.stop_event) if use_tether else None
            settings = Settings.load()
        except Exception as error:
            self.messages.put(f"작업기 오류: {error}")
            return
        while not self.stop_event.is_set():
            try:
                self.work(settings, tether, limits)
                return
            except (ZzikkoError, FailSafeException) as error:
                # 로그인·권한·서버 주소 문제나 마우스 비상 정지는 사람이 확인해야 한다.
                self.messages.put(f"작업기 오류: {error}")
                return
            except Exception as error:
                self.messages.put(f"예상하지 못한 오류 · {type(error).__name__}: {error} · "
                                  f"{RESTART_SECONDS}초 후 자동으로 다시 시작합니다.")
                self.stop_event.wait(RESTART_SECONDS)

    def work(self, settings, tether, limits):
        client = Zzikko(settings)
        with client.session, sync_playwright() as playwright:
            retry_connection(client.session, client.login, stage="찍고 로그인 중",
                             say=self.messages.put, stop=self.stop_event)
            if self.stop_event.is_set():
                return
            launch_browser = partial(open_chrome, playwright)
            self.log_ip()
            self.messages.put("서버 연결 완료. 검사 작업을 기다리는 중입니다.")
            watch_queue(
                launch_browser, settings.api_base, client.session, None, client.login,
                stop=self.stop_event, say=self.messages.put, tether=tether, max_jobs=self.max_jobs, batch_limits=limits,
                log_ip=partial(confirm_browser, log_ip=self.log_ip, stop_event=self.stop_event, tether=tether),
            )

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
            for field in self.batch_fields:
                field.configure(state="normal")
            self.tether_box.configure(state="normal")
            self.start_button.configure(state="normal")
            self.stop_button.configure(state="disabled")
            self.status.set("중지됨")
        self.root.after(100, self.refresh)


if __name__ == "__main__":
    root = tk.Tk()
    RankWindow(root)
    root.mainloop()

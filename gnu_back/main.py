import os
import threading
import tkinter as tk
from tkinter import messagebox

from ongo import goScript, joinScript


def main():
    root = tk.Tk()
    root.title("그누보드 자동화")
    root.resizable(False, False)
    frame = tk.LabelFrame(root, text="버튼", padx=60, pady=10)
    frame.pack(padx=10, pady=5)
    test_mode = tk.IntVar()
    tk.Checkbutton(frame, text="테스트", variable=test_mode).pack()

    def start(action, options, required):
        missing = [key for key in required if not os.environ.get(key, "").strip()]
        if missing:
            messagebox.showerror("설정 확인", "환경 변수를 설정해 주세요.\n\n" + "\n".join(missing))
            return

        def run():
            try:
                action(options)
            finally:
                finished.set()

        def check_finished():
            if finished.is_set():
                post_button.config(state=tk.NORMAL)
                join_button.config(state=tk.NORMAL)
            else:
                root.after(200, check_finished)

        finished = threading.Event()
        post_button.config(state=tk.DISABLED)
        join_button.config(state=tk.DISABLED)
        threading.Thread(target=run, daemon=True).start()
        root.after(200, check_finished)

    post_button = tk.Button(
        frame, text="작업 시작", width=18,
        command=lambda: start(goScript, {"test_val": test_mode.get()}, (
            "GNU_BACK_API_URL", "GNU_BACK_PC_ID",
            "GNU_BACK_NEWS_CLIENT_ID", "GNU_BACK_NEWS_CLIENT_SECRET",
        )),
    )
    post_button.pack()
    join_button = tk.Button(
        frame, text="회원 가입", width=18,
        command=lambda: start(joinScript, {}, (
            "GNU_BACK_API_URL", "GNU_BACK_JOIN_ID", "GNU_BACK_JOIN_PASSWORD",
            "GNU_BACK_JOIN_NAME", "GNU_BACK_JOIN_NICKNAME", "GNU_BACK_JOIN_EMAIL",
        )),
    )
    join_button.pack()
    root.mainloop()


if __name__ == "__main__":
    main()

"""찍고를 **5분마다 들여다보고**, 승인된 원고가 있으면 작업한다.

    확인 → '작성 대기' 원고가 있으면 → 잠깐 알리고 → 작업(`run_login.run`) → 다시 기다림

⚠️ **실패한 프로필은 다시 시도하지 않는다.** 원고가 그대로 남아 있으니 다음 확인 때
   또 시작하게 되는데, 그러면 5분마다 네이버 로그인을 두드리는 꼴이 된다. 계정이 막힌다.
   시작을 다시 누르면 처음부터 다시 본다.
⚠️ 한 번에 프로필마다 원고 하나다. 나머지는 다음 확인 때 이어서 한다.
"""
from __future__ import annotations

import time

import human
import run_login as work
from config import Settings
from zzikko import Zzikko

#: 서버를 들여다보는 간격(초)
CHECK_SECONDS = 5 * 60
#: 원고를 찾고 마우스를 잡기 전에 알려 주는 시간(초). 그 사이 '중지' 를 누를 수 있다
NOTICE_SECONDS = 15
#: '입력 중' 에서 이만큼 멈춰 있으면 서버가 다시 내준다 (backend `blogDrafts.claim`)
STALE_SECONDS = 30 * 60


class Watcher:
    def __init__(self, status=lambda text: None) -> None:
        self.status = status
        self.held: set[str] = set()
        self._writing: dict[int, float] = {}

    def drafts(self) -> list[dict]:
        """지금 쓸 수 있는 원고들. 프로필이 지워진 것은 뺀다."""
        # 매번 새로 붙는다 — 작업하며 IP 가 바뀌면 전에 맺은 연결은 죽어 있다
        api = Zzikko(Settings.load())
        api.login()
        items = [d for d in api.drafts() if d.get("profile")]

        now = time.monotonic()
        writing = {d["id"] for d in items if d["status"] == "writing"}
        self._writing = {i: self._writing.get(i, now) for i in writing}
        return [d for d in items if d["status"] == "queued"
                or (d["id"] in writing and now - self._writing[d["id"]] >= STALE_SECONDS)]

    def check(self) -> None:
        """한 번 들여다보고, 있으면 작업까지 한다."""
        ready: dict[str, set[int]] = {}
        for draft in self.drafts():
            if draft["profile"] not in self.held:
                ready.setdefault(draft["profile"], set()).add(draft["id"])
        if not ready or work.stopped():
            return

        work.say("")
        work.say("작성 대기 원고: " + ", ".join(f"{name} {len(ids)}개" for name, ids in ready.items()))
        work.say(f"  {NOTICE_SECONDS}초 뒤 시작합니다. 마우스가 움직이니 PC 를 쓰지 마세요 (안 되면 '중지')")
        self.status(f"{NOTICE_SECONDS}초 뒤 작업 시작")
        human.call_human()
        work.nap(NOTICE_SECONDS)
        if work.stopped():
            return

        self.status("작업 중…")
        try:
            work.run(keep=False, names=set(ready))
        except Exception:
            self.held |= set(ready)  # 어디까지 했는지 모른다. 되풀이하지 않는다
            raise
        if work.stopped():
            return

        # 원고가 하나도 안 줄었으면 실패한 것이다.
        # 확인조차 못 하면 줄었는지 모르므로 멈춰 두는 쪽을 고른다
        try:
            left = {d["id"] for d in self._open()}
        except Exception:
            self.held |= set(ready)
            raise
        for name, ids in ready.items():
            if ids <= left:
                self.held.add(name)
                work.say(f"  !! [{name}] 끝까지 마치지 못했습니다. 다시 시작할 때까지 이 프로필은 건너뜁니다")
                human.call_human()

    def _open(self) -> list[dict]:
        api = Zzikko(Settings.load())
        api.login()
        return [d for d in api.drafts() if d["status"] in ("queued", "writing")]

    def loop(self) -> None:
        """중지를 누를 때까지 돈다. 서버에 못 붙어도 죽지 않고 다음에 다시 본다."""
        work.say(f"{CHECK_SECONDS // 60}분마다 작성 대기 원고를 확인합니다")
        failed = ""
        while not work.stopped():
            self.status("확인 중…")
            try:
                self.check()
                failed = ""
            except Exception as error:
                text = f"{type(error).__name__}: {error}"
                if text != failed:  # 같은 오류를 5분마다 쌓지 않는다
                    work.say(f"확인하지 못했습니다. 다음에 다시 봅니다. {text}")
                failed = text
            if work.stopped():
                break
            upcoming = time.strftime("%H:%M", time.localtime(time.time() + CHECK_SECONDS))
            self.status(f"기다리는 중 · 다음 확인 {upcoming}" + (" · 서버 연결 안 됨" if failed else ""))
            work.nap(CHECK_SECONDS)
        work.say("멈췄습니다")

"""프로필 하나로 크롬을 띄운다 (IP 한 쌍).

프로필 폴더에 쿠키가 남으므로 **두 번째 실행부터는 로그인이 유지된다.**
프록시는 Playwright 의 context 단위 설정이라, 프로필마다 다른 IP 로 나간다.
"""
from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable

from playwright.sync_api import BrowserContext, sync_playwright

from config import Account, Profile

# 자동화 티가 나는 기본값만 되돌린다 (navigator.webdriver 등)
STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
Object.defineProperty(navigator, 'languages', {get: () => ['ko-KR', 'ko']});
Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
window.chrome = window.chrome || {runtime: {}};
"""

PC_WINDOW = (1280, 900)

LAUNCH_ARGS = [
    "--disable-blink-features=AutomationControlled",
    "--no-default-browser-check",
    "--no-first-run",
    f"--window-size={PC_WINDOW[0]},{PC_WINDOW[1]}",
    "--window-position=0,0",
]


@contextmanager
def launch(profile: Profile, account: Account, headless: bool = False):
    """그 아이디의 크롬 폴더를, 그 프로필의 IP 로 연다.

    폴더는 아이디마다 따로고 IP 는 프로필 단위로 같다 (`Profile.dir_for` 참고).

    ⚠️ 같은 폴더를 두 번 동시에 열면 크롬이 폴더를 잠가서 두 번째가 죽는다.
    한 아이디는 **한 번에 하나씩** 돌린다.
    """
    user_dir = profile.dir_for(account)
    user_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        # ⚠️ UA 를 덮지 않는다 — 크롬이 스스로 보내는 윈도우 UA 가 클라이언트 힌트까지
        #    저절로 맞아서 제일 깔끔하다.
        context: BrowserContext = p.chromium.launch_persistent_context(
            user_data_dir=str(user_dir),
            headless=headless,
            args=LAUNCH_ARGS,
            proxy=profile.proxy,
            locale="ko-KR",
            timezone_id="Asia/Seoul",
            no_viewport=True,
        )
        context.add_init_script(STEALTH_JS)

        try:
            yield context
        finally:
            context.close()


def keep_alive(context: BrowserContext, wait: Callable[[], object]) -> None:
    """사람을 기다리는 동안(`wait`) **크롬이 멈추지 않게** 계속 돌봐 준다.

    ⚠️ 여기서 그냥 기다리면 사람이 누른 링크가 `about:blank` 에서 멈춘다. 새 탭은 Playwright 가
    이어 줘야 열리는데, 파이썬이 멈춰 있으면 크롬이 보낸 소식이 쌓이다 꽉 차서 Playwright 까지
    멈춘다. 네이버 메인처럼 요청이 많은 화면은 몇 초 만에 그렇게 된다(실측: 새 탭 8개 중 0개).

    그래서 기다리는 건 다른 스레드에 맡기고, 여기서는 가벼운 것을 계속 물어 쌓인 소식을 비운다.
    `wait` 안에서 Playwright 를 부르지 말 것 — 다른 스레드에서는 못 쓴다.
    """
    errors: list[BaseException] = []

    def work() -> None:
        try:
            wait()
        except BaseException as error:
            errors.append(error)

    waiter = threading.Thread(target=work, daemon=True)
    waiter.start()
    alive = True
    while waiter.is_alive():
        if alive:
            try:
                context.cookies("https://www.naver.com")
            except Exception:
                alive = False  # 사람이 크롬을 닫았다. 답만 기다린다
        waiter.join(0.1)
    if errors:
        raise errors[0]


def measure_ip(context: BrowserContext) -> str | None:
    """지금 이 브라우저가 밖에서 어떤 IP 로 보이는지.

    **파이썬이 아니라 브라우저로 잰다** — 네이버가 실제로 보게 될 IP 가 이것이기 때문이다.
    프록시를 쓰면 PC 의 IP 와 다르다.
    """
    page = context.new_page()
    try:
        page.goto("https://api.ipify.org?format=json", wait_until="domcontentloaded", timeout=20000)
        return str(json.loads(page.inner_text("pre, body"))["ip"])
    except Exception as error:  # 네트워크·형식 무엇이든 — 모르면 작업하지 않는 게 맞다
        print(f"  IP 확인 실패 ({type(error).__name__})")
        return None
    finally:
        page.close()


# 찍은 화면이 쌓이는 곳 (git 에 올라가지 않는다)
SHOT_DIR = Path(__file__).resolve().parent / "shots"


def save_shot(context: BrowserContext, name: str) -> str | None:
    """지금 창을 사진으로 남긴다.

    막힌 자리를 나중에 눈으로 보려고 남긴다. 글자만으로는 무엇이 막았는지 모를 때가 많다.

    ⚠️ **로그인된 화면이 그대로 찍힌다.** 이 폴더는 이 PC 에만 두고 올리지 않는다.
    """
    # 빈 탭(about:blank)이 아니라 **실제로 뭘 띄우고 있는 탭**을 찍는다.
    # persistent context 는 시작할 때 빈 탭을 하나 들고 있어서, pages[0] 을 찍으면 흰 화면이 나온다.
    pages = [pg for pg in context.pages if not pg.url.startswith("about:")]
    page = pages[-1] if pages else (context.pages[0] if context.pages else None)
    if page is None:
        return None
    SHOT_DIR.mkdir(parents=True, exist_ok=True)
    path = SHOT_DIR / f"{time.strftime('%m%d-%H%M%S')}-{name}.png"
    try:
        page.wait_for_timeout(400)  # 그리는 중에 찍히지 않게 잠깐 둔다
        page.screenshot(path=str(path), full_page=False)
        return str(path)
    except Exception as error:
        print(f"  화면을 찍지 못했습니다 ({type(error).__name__})")
        return None

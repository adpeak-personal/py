"""네이버 로그인 **확인** — 로그인은 사람이 한다.

    PC 네이버를 연다 → 로그인돼 있으면 그대로 간다 → 아니면 창을 띄우고 기다린다

예전에는 프로그램이 아이디·비밀번호를 넣었다. 네이버가 화면을 바꿀 때마다 막히고
보호조치에도 걸려서 뺐다(2026-12). 크롬 프로필 폴더에 쿠키가 남으므로 한 번 로그인하면
오래 간다 — 사람이 가끔 한 번 해 주는 편이 싸다.

⚠️ 그래서 **비밀번호를 받지도, 들고 있지도 않는다.**
"""
from __future__ import annotations

import time
from typing import Callable

from playwright.sync_api import BrowserContext, Page
from playwright.sync_api import Error as PlaywrightError

import human
from config import Account

LogFn = Callable[[str], None]

PC_HOME = "https://www.naver.com"
# 로그인 영역. 로그아웃 상태면 이 안에 "로그인" 버튼 글자가 있다
PC_ACCOUNT_BOX = "#account"
# 네이버가 로그인하면 심는 쿠키. 화면 구조가 바뀌어도 이건 그대로다
LOGIN_COOKIES = ("NID_AUT", "NID_SES")

# 결과
OK = "ok"
NEED_HUMAN = "need_human"  # 로그인하지 않은 채로 끝났다
FAILED = "failed"  # 크롬을 열지 못했다


def _has_login_cookies(context: BrowserContext) -> bool:
    try:
        names = {c["name"] for c in context.cookies(PC_HOME)}
    except Exception:
        return False
    return all(name in names for name in LOGIN_COOKIES)


def will_last(context: BrowserContext) -> bool:
    """크롬을 닫아도 로그인이 남는지. '로그인 상태 유지' 를 안 켜면 쿠키에 기한이 없어서
    (`expires` 가 -1) 크롬을 닫는 순간 같이 사라진다."""
    kept = {c["name"] for c in context.cookies(PC_HOME) if c.get("expires", -1) > 0}
    return all(name in kept for name in LOGIN_COOKIES)


def logged_in(context: BrowserContext, page: Page, log: LogFn = print, timeout: float = 8.0) -> bool:
    """**PC 메인에서** 로그인 상태인지. 두 가지가 **같이** 맞아야 로그인으로 본다.

    - **쿠키**: 로그인하면 `NID_AUT`·`NID_SES` 가 생긴다. 화면이 바뀌어도 그대로다.
    - **로그인 영역**: 로그아웃이면 `#account` 안에 "로그인" 버튼이 있다.
      쿠키만 남고 세션은 끊긴 경우를 이걸로 걸러낸다.

    ⚠️ **둘 중 하나라도 아니면 로그인 안 된 것으로 본다.** 아니라고 잘못 보면 창이 한 번 더
    뜰 뿐이지만, 되었다고 잘못 보면 세션도 없이 글을 쓰러 간다.

    ⚠️ **`#account` 는 늦게 그려진다.** 로드 직후에는 비어 있어서, 글자가 찰 때까지 본다.
    """
    deadline = time.time() + timeout
    text = ""
    while True:
        try:
            box = page.locator(PC_ACCOUNT_BOX).first
            if box.count():
                text = (box.inner_text(timeout=1500) or "").strip()
        except Exception:
            pass  # 아직 그리는 중
        if text or time.time() >= deadline:
            break
        time.sleep(0.4)

    cookie = _has_login_cookies(context)
    if not text:
        log(f"     PC 로그인 영역({PC_ACCOUNT_BOX})이 안 떴습니다. 쿠키로만 봅니다 ({'있음' if cookie else '없음'})")
        return cookie
    return cookie and not ("로그인" in text and "로그아웃" not in text)


def ensure_login(
    context: BrowserContext,
    account: Account,
    alert: Callable[[str], object],
    stopped: Callable[[], bool] = lambda: False,
    log: LogFn = print,
) -> str:
    """로그인돼 있으면 OK. 아니면 **사람이 로그인할 때까지** 창을 띄우고 기다린다.

    확인을 눌러도 아직 안 돼 있으면 다시 띄운다. 이 아이디만 건너뛰려면 크롬 창을 닫고 확인을,
    전부 그만두려면 '중지' 를 누른다.
    """
    log(f"  {account.login_id}: PC 네이버를 여는 중...")
    again = ""
    while True:
        # 로그인하면서 탭을 닫거나 새로 열었을 수 있다
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.goto(PC_HOME, wait_until="domcontentloaded")
        except PlaywrightError as error:
            if again and "closed" in str(error):
                log(f"  {account.login_id}: 크롬 창이 닫혀 있어 건너뜁니다")
                return NEED_HUMAN
            raise
        human.focus_window(page)
        human.rest(1.0, 2.0)
        if logged_in(context, page, log):
            log(f"  {account.login_id}: 로그인되어 있음")
            return OK
        if stopped():
            return NEED_HUMAN

        log(f"  {account.login_id}: 로그인이 안 되어 있습니다. 직접 로그인할 때까지 기다립니다")
        human.call_human()
        alert(
            f"{again}크롬 창에서 네이버에 직접 로그인해 주세요.\n\n"
            f"아이디: {account.login_id}\n"
            "'로그인 상태 유지'를 꼭 켜 주세요. 안 켜면 다음에 또 로그인해야 합니다.\n\n"
            "로그인을 마친 뒤 확인을 누르면 이어서 작업합니다.\n"
            "이 아이디를 건너뛰려면 크롬 창을 닫고 확인을 누르세요."
        )
        if stopped():
            return NEED_HUMAN
        again = "아직 로그인이 안 되어 있어요.\n\n"

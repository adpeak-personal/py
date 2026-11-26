"""네이버 메인 → **블로그 탭 → 글쓰기** 까지.

로그인이 끝나면 PC 화면에 있다. 거기서 사람이 하는 길을 그대로 간다.

    www.naver.com → 블로그(바로가기) → 글쓰기 → 편집기

주소를 바로 치고 들어가지 않는 이유: 로그인에서 보호조치가 걸리는 게 "너무 빠르고
사람 같지 않다" 였다. 같은 이유로 여기서도 **보이는 것을 진짜 마우스로 누른다.**
단, 바로가기 목록은 사람마다 다르게 추천되므로 블로그가 없을 때만 주소로 간다.

편집기는 `mainFrame` **iframe 안**에 있다. 이걸 모르면 아무 선택자도 안 잡힌다.

⚠️ **글은 쓰지 않는다.** 제목 칸에 커서를 두고 끝낸다 — 무엇을 쓸지는 다음 일이다.
"""
from __future__ import annotations

import re
import time
from typing import Callable

from playwright.sync_api import BrowserContext, Frame, Page

import human

LogFn = Callable[[str], None]

NAVER_MAIN = "https://www.naver.com"
BLOG_HOME = "https://blog.naver.com"

# 메인 아래쪽 바로가기 줄. 그 안에서 '블로그' 글자를 찾는다
SHORTCUT_LINK = "#shortcutArea a.link_service"
# 블로그 홈 오른쪽 위 내 정보. [내 블로그, 글쓰기] 두 개가 들어 있다.
# ⚠️ 로그아웃이면 `ng-hide` 가 붙어 안 보인다 — 보일 때까지 기다리는 게 로그인 확인도 된다
MY_BLOG_MENU = ".menu_my_blog .item"

# ── 편집기(스마트에디터 ONE) ─────────────────────────────
WRITE_FRAME = "mainFrame"
TITLE_AREA = ".se-section-documentTitle"
BODY_AREA = ".se-component-content"
# 처음 들어가면 뜨는 도움말 패널
HELP_CLOSE = ".se-help-panel-close-button"
# "작성 중인 글이 있습니다" — 불러오지 않는다(취소)
DRAFT_CANCEL = ".se-popup-button-cancel"


def _only(page: Page, selector: str, text: str):
    """그 선택자 중 **글자가 딱 맞는** 하나.

    순서(`[1]` 같은 것)로 고르지 않는다 — 네이버가 메뉴를 하나 끼워 넣으면 엉뚱한
    것을 누르게 된다. 글자는 메뉴 이름이라 잘 안 바뀐다.
    """
    return page.locator(selector).filter(has_text=re.compile(f"^{re.escape(text)}$")).first


def _visible(locator, timeout: float = 15.0) -> bool:
    try:
        locator.wait_for(state="visible", timeout=int(timeout * 1000))
        return True
    except Exception:
        return False


def _wait_navigation(
    context: BrowserContext, page: Page, before: set, want: str, log: LogFn, timeout: float = 20.0
) -> Page | None:
    """누른 뒤를 기다린다 — **새 탭이든 같은 탭의 주소 변화든.**

    ⚠️ 한 번만 보고 판단하면 안 된다. 네이버 바로가기는 새 탭으로 열리는데, 탭이
    목록에 잡히기까지 잠깐 걸린다. 한 번 보고 없다고 넘어가면 그냥 메인에 남는다.

    `want` 는 가려는 곳의 주소 조각(`blog.naver.com` 같은 것)이다.
    """
    deadline = time.time() + timeout
    while time.time() < deadline:
        for fresh in [pg for pg in context.pages if pg not in before]:
            try:
                fresh.wait_for_load_state("domcontentloaded", timeout=5000)
            except Exception:
                pass
            if want in fresh.url:
                return fresh
        if want in page.url:
            return page
        time.sleep(0.5)
    return None


def enter_blog_tab(context: BrowserContext, page: Page, log: LogFn = print) -> Page:
    """메인에서 **블로그 바로가기**를 누른다. 블로그 홈 페이지를 돌려준다.

    새 탭으로 열릴 수도, 같은 탭에서 옮겨갈 수도 있어서 둘 다 받는다.
    """
    if NAVER_MAIN not in page.url:
        page.goto(NAVER_MAIN, wait_until="domcontentloaded")
        human.rest(1.2, 2.2)

    human.focus_window(page)
    link = _only(page, SHORTCUT_LINK, "블로그")

    if not _visible(link, 8):
        # 바로가기는 사람마다 다르게 추천된다. 없으면 주소로 간다
        log("     바로가기에 블로그가 없습니다. 주소로 들어갑니다")
        page.goto(BLOG_HOME, wait_until="domcontentloaded")
        human.rest(1.5, 2.6)
        return page

    log("     블로그 바로가기를 누릅니다")
    before = set(context.pages)
    if not human.click_locator(page, link, "블로그 바로가기", log):
        link.click()

    blog = _wait_navigation(context, page, before, "blog.naver.com", log, timeout=8)

    if blog is None:
        # ⚠️ 네이버 바로가기는 **평범한 왼쪽 클릭을 가로챈다.** 실측에서 보이는 자리를
        #    정확히 눌러도(가린 것도 없었다) 아무 일도 안 일어났고, ctrl+클릭은 됐다.
        #    사람도 링크를 새 탭으로 열 때 이렇게 하므로 이 길로 한 번 더 해 본다.
        log("     반응이 없습니다. 새 탭으로 열어 봅니다 (ctrl+클릭)")
        try:
            link.click(modifiers=["Control"])
        except Exception as error:
            log(f"     ctrl+클릭도 안 됐습니다 ({type(error).__name__})")
        blog = _wait_navigation(context, page, before, "blog.naver.com", log, timeout=12)

    if blog is None:
        log("     그래도 안 갑니다. 주소로 들어갑니다")
        page.goto(BLOG_HOME, wait_until="domcontentloaded")
        human.rest(1.5, 2.6)
        return page
    if blog is not page:
        log("     새 탭에서 열렸습니다")
    human.focus_window(blog)
    human.rest(1.0, 2.0)
    return blog


def open_write(context: BrowserContext, page: Page, log: LogFn = print) -> Page | None:
    """블로그 홈에서 **글쓰기**를 누른다. 새로 열린 편집기 탭을 돌려준다.

    `글쓰기` 는 `target="_blank"` 라 새 탭으로 열린다. 그 탭이 안 뜨면 None.
    """
    human.focus_window(page)
    write = _only(page, MY_BLOG_MENU, "글쓰기")

    if not _visible(write, 15):
        log("     '글쓰기' 가 안 보입니다 (로그인이 풀렸을 수 있습니다)")
        return None

    log("     글쓰기를 누릅니다")
    before = set(context.pages)
    if not human.click_locator(page, write, "글쓰기", log):
        write.click()

    # 새 탭을 기다린다. 같은 탭에서 옮겨가는 경우도 받는다
    deadline = time.time() + 25
    while time.time() < deadline:
        fresh = [pg for pg in context.pages if pg not in before]
        if fresh:
            editor = fresh[-1]
            editor.wait_for_load_state("domcontentloaded")
            log(f"     편집기 탭이 열렸습니다")
            human.focus_window(editor)
            return editor
        if "Write" in page.url or "PostWrite" in page.url:
            log("     같은 탭에서 편집기로 옮겨갔습니다")
            return page
        time.sleep(0.5)

    log("     편집기 탭이 열리지 않았습니다")
    return None


def _frame(page: Page, timeout: float = 30.0) -> Frame | None:
    """편집기가 들어 있는 `mainFrame` 을 기다린다."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        frame = page.frame(name=WRITE_FRAME)
        if frame is not None and frame.url and "about:blank" not in frame.url:
            return frame
        time.sleep(0.5)
    return None


def ready_editor(page: Page, log: LogFn = print) -> Frame | None:
    """편집기를 **글 쓸 수 있는 상태**로 만든다.

    들어가면 도움말 패널과 "작성 중인 글" 안내가 끼어든다. 둘을 치우고 제목 칸에
    커서를 둔다. 제목이 눌리면 준비가 끝난 것으로 본다.
    """
    frame = _frame(page)
    if frame is None:
        log(f"     편집기({WRITE_FRAME})를 찾지 못했습니다")
        return None
    human.rest(1.5, 2.5)

    # "작성 중인 글이 있습니다" — 불러오지 않는다. 지난 글이 섞이면 안 된다
    draft = frame.locator(DRAFT_CANCEL).first
    if _visible(draft, 4):
        log("     작성 중인 글 안내 — 취소를 누릅니다")
        if not human.click_locator(page, draft, "작성 중인 글 취소", log):
            draft.click()
        human.rest(0.8, 1.6)

    # 도움말 패널 닫기
    helper = frame.locator(HELP_CLOSE).first
    if _visible(helper, 4):
        log("     도움말 패널을 닫습니다")
        if not human.click_locator(page, helper, "도움말 닫기", log):
            helper.click()
        human.rest(0.8, 1.6)

    title = frame.locator(TITLE_AREA).first
    if not _visible(title, 15):
        log(f"     제목 칸({TITLE_AREA})이 안 보입니다")
        return None

    log("     제목 칸을 누릅니다")
    if not human.click_locator(page, title, "제목 칸", log):
        title.click()
    human.rest(1.0, 2.0)
    return frame


def go_write(context: BrowserContext, page: Page, log: LogFn = print) -> tuple[Page, Frame] | None:
    """메인 → 블로그 → 글쓰기 → 제목 칸까지 한 번에.

    끝나면 `(편집기 탭, mainFrame)`. 어디서든 막히면 None — 그때는 부르는 쪽이
    화면을 남기고 사람을 부른다.
    """
    blog = enter_blog_tab(context, page, log)
    editor = open_write(context, blog, log)
    if editor is None:
        return None
    frame = ready_editor(editor, log)
    if frame is None:
        return None
    return editor, frame

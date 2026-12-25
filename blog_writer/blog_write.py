"""네이버 메인 → **블로그 탭 → 글쓰기 → 글 적기** 까지.

로그인이 끝나면 PC 화면에 있다. 거기서 사람이 하는 길을 그대로 간다.

    www.naver.com → 블로그(바로가기) → 글쓰기 → 편집기 → 제목·본문·사진

**옛 프로그램(`py/yong-prev/blog_auto_server_mix` 의 `func.writeBlog`)을 그대로
옮긴 것이다.** 그게 실제로 돌았던 길이기 때문이다. 다만 멈출 만한 것들은 뺐다.

  - 끝이 없는 `while True` → 횟수·시간이 정해진 기다림으로
  - `pg.alert('아이디 생성 체크하기!!')` 처럼 **중간에 사람을 묶어 두는 창** → 로그로
  - `pg.press('F5')` 연타 → 안 함 (새로 고치면 쓰던 글이 날아간다)
  - `focus_window('Chrome')` (창 제목으로 찾기) → 그 탭을 직접 앞으로
  - `driver.close()` 로 탭 닫기 → 안 함 (어느 탭인지 잃어버린다)

⚠️ **네이버의 링크들은 평범한 왼쪽 클릭을 가로챈다.** 실측에서 보이는 자리를
   정확히 눌러도(가린 것도 없고 `elementFromPoint` 도 그 링크였다) 아무 일도
   일어나지 않았고, **ctrl+클릭은 됐다.** 그래서 누르는 일은 `_open_link` 로 묶어
   클릭 → ctrl+클릭 → 주소 순으로 내려간다.

⚠️ 편집기는 `mainFrame` **iframe 안**에 있다. 이걸 모르면 아무 선택자도 안 잡힌다.
⚠️ 글을 적는 것(`write_post`)과 발행(`publish`)은 따로다. 시험 글은 발행하지 않는다.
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

# 메인 아래쪽 바로가기 줄.
# ⚠️ **주소로 고른다.** 글자('블로그')는 못 찾을 때가 있다 — 이 줄은 그때그때
#    추천이 바뀌어서 블로그가 아예 없을 수도 있다. 그때 "몇 번째" 로 고르면
#    실측에서 **메일**을 눌러 mail.naver.com 이 열렸고, 안 열렸다고 판단해
#    같은 걸 세 번 열어 탭이 셋 쌓였다. 없으면 누르지 않고 주소로 간다.
SHORTCUT_AREA = "#shortcutArea"
SHORTCUT_LINK = "#shortcutArea a.link_service"
SHORTCUT_HREF = '#shortcutArea a[href*="blog.naver.com"]'
# 블로그 홈 오른쪽 위 내 정보. [내 블로그, 글쓰기] 순서로 들어 있다.
# ⚠️ 로그아웃이면 `ng-hide` 가 붙어 안 보인다 — 보일 때까지 기다리는 게 로그인 확인도 된다
# ⚠️ `.item` 까지 박지 않는다 — 지금은 `a.item` 이지만 클래스가 떨어져도 잡히게
#    그냥 `a` 로 둔다. 어차피 글자(글쓰기)나 순서로 고른다
MY_BLOG_MENU = ".menu_my_blog a"
# 글자로 못 고를 때 쓸 순서 (0: 내 블로그, 1: 글쓰기)
WRITE_INDEX = 1

# ── 편집기(스마트에디터 ONE) ─────────────────────────────
WRITE_FRAME = "mainFrame"
# 글쓰기 페이지 주소에 들어가는 표. 중간에 넘어가는 주소도 있어서 여러 개 본다
WRITE_URL_MARKS = ("GoBlogWrite", "postwrite", "PostWriteForm", "Redirect=Write")
# 글쓰기 페이지에만 있는 로고. ⚠️ 클래스 이름에 섞인 글자가 붙어 있어서 네이버가
# 배포할 때마다 바뀔 수 있다 — 그래서 이것만 믿지 않고 주소·글 블록과 같이 본다
WRITE_LOGO = ".logo__xhwq4"

# ⚠️ **제목과 본문은 이 블록의 순서로 잡는다.** 옛 프로그램이 그렇게 해서 돌았다 —
#    `writeArea[0]` 이 제목, `writeArea[1]` 이 본문이다. 제목 칸을 바로 찾으려 하면
#    껍데기만 잡혀서 커서가 안 들어간다(그래서 글이 하나도 안 써졌다).
COMPONENT = ".se-component-content"
TITLE_INDEX = 0
BODY_INDEX = 1
TITLE_AREA = ".se-section-documentTitle"

IMAGE_BUTTON = ".se-image-toolbar-button"
# 본문에 들어간 사진 한 장 (들어갔는지 세어 본다)
IMAGE_BLOCK = ".se-component.se-image"
# 글자에 링크 걸기. 옛 프로그램(`blog_auto_server_mix/func.py`)이 쓰던 자리 그대로다
LINK_BUTTON = ".se-link-toolbar-button"
LINK_INPUT = ".se-custom-layer-link-input"
LINK_APPLY = ".se-custom-layer-link-apply-button"
# 주소를 적으면 편집기가 멋대로 붙이는 미리보기 카드
LINK_CARD = ".se-component.se-oglink"
# 정렬 버튼. **지금 커서 자리의 정렬을 이름으로 보여준다** — 가운데면 `se-align-center-…` 다.
# 누르면 [왼쪽, 가운데, 오른쪽, 양쪽] 이 펼쳐진다 (옛 프로그램이 쓰던 자리)
ALIGN_BUTTON = '[class*="se-align-"][class*="-toolbar-button"]'
ALIGN_CENTER = ".se-align-center-toolbar-button"
ALIGN_OPTIONS = ".se-toolbar-option.se-toolbar-option-align button"
ALIGN_CENTER_INDEX = 1
# 본문 글 한 줄
BODY_LINE = ".se-text-paragraph"
# 처음 들어가면 뜨는 도움말 패널
HELP_CLOSE = ".se-help-panel-close-button"
# "작성 중인 글이 있습니다" — 불러오지 않는다(취소)
DRAFT_CANCEL = ".se-popup-button-cancel"
# 사진 올리다 터졌을 때 뜨는 확인 버튼
IMG_ERROR_CONFIRM = ".se-popup-button.se-popup-button-confirm"
# 오른쪽 위 '발행' 과, 그걸 누르면 열리는 설정 창 맨 아래의 '발행'. 옛 프로그램이 쓰던 자리다.
# 뒤에 붙는 글자는 네이버가 배포할 때마다 바뀌므로 앞부분만 본다
PUBLISH_OPEN = '[class*="publish_btn__"]'
PUBLISH_CONFIRM = '[class*="confirm_btn__"]'
# 발행되면 편집기 자리가 그 글로 바뀐다. 글 주소에는 글 번호가 들어 있다
POST_URL = re.compile(r"blog\.naver\.com/(?:[^/?#]+/\d{6,}|PostView\.(?:naver|nhn)\?.*\blogNo=\d+)")
# 글자 사이 쉼(ms). 옛 프로그램의 `keyboard.write(delay=0.05)` 와 같은 속도
TYPE_DELAY = 50


# ── 자리 찾기·누르기 ─────────────────────────────────────
def _visible(locator, timeout: float = 15.0) -> bool:
    try:
        locator.wait_for(state="visible", timeout=int(timeout * 1000))
        return True
    except Exception:
        return False


def _click(page: Page, locator, label: str, log: LogFn) -> bool:
    """진짜 마우스로 누르고, 못 하면 평범한 클릭으로."""
    if human.click_locator(page, locator, label, log):
        return True
    try:
        locator.click(timeout=8000)
        human.rest(0.4, 1.0)
        return True
    except Exception as error:
        log(f"     {label} 을 누르지 못했습니다 ({type(error).__name__})")
        return False


def _key(page: Page, *keys: str) -> None:
    """엔터·Esc 처럼 **글 모양을 잡는 키**는 브라우저에게 직접 시킨다.

    ⚠️ pyautogui 는 운영체제에서 **앞에 있는 창**으로 키를 보낸다. 창이 뒤로 밀려
    있으면 엉뚱한 프로그램에 꽂힌다. 글 쓰는 동안은 흉내보다 **들어가는 게** 중요하다.
    """
    try:
        page.keyboard.press("+".join(keys))
    except Exception:
        pass
    human.rest(0.4, 1.0)


def _pick(page: Page, selector: str, text: str, index: int, log: LogFn):
    """그 메뉴 하나를 고른다 — **글자로 먼저, 안 되면 순서로.**

    글자로 고르는 게 먼저인 이유: 네이버가 메뉴를 하나 끼워 넣으면 순서가 밀려
    엉뚱한 것을 누르게 된다. 다만 글자가 바뀌거나 아이콘 글자가 섞여 들어오는
    경우도 있어서, 못 찾으면 순서로 내려간다.
    """
    items = page.locator(selector)
    exact = items.filter(has_text=re.compile(rf"^\s*{re.escape(text)}\s*$")).first
    if exact.count():
        return exact
    loose = items.filter(has_text=text).first
    if loose.count():
        log(f"     '{text}' 를 글자 일부로 찾았습니다")
        return loose
    log(f"     '{text}' 를 글자로 못 찾아 {index + 1}번째로 고릅니다")
    return items.nth(index)


# ── 탭 잡기 ──────────────────────────────────────────────
def _describe(page: Page) -> str:
    """탭 하나를 한 줄로. **어느 탭에서 일하고 있는지 로그에 남기려고** 쓴다."""
    try:
        title = (page.title() or "").strip()
    except Exception:
        title = "(제목 못 읽음)"
    return f'"{title[:30]}" {(page.url or "")[:60]}'


def _is_blog_page(page: Page) -> bool:
    return "blog.naver.com" in (page.url or "")


def _is_write_page(page: Page) -> bool:
    """이 탭이 **글쓰기 페이지**인지.

    셋 중 하나라도 맞으면 그렇다고 본다. 주소만 보면 안 된다 — 편집기 주소는
    그때그때 다르고 중간에 넘어가는 주소도 있다.
      1. 주소에 글쓰기 표가 있다
      2. 글쓰기 페이지에만 있는 로고가 있다
      3. `mainFrame` 안에 글 블록이 있다 (제일 확실하다)
    """
    url = (page.url or "").lower()
    if any(mark.lower() in url for mark in WRITE_URL_MARKS):
        return True
    try:
        if page.locator(WRITE_LOGO).count():
            return True
    except Exception:
        pass
    frame = page.frame(name=WRITE_FRAME)
    if frame is not None:
        try:
            if frame.locator(COMPONENT).count() or frame.locator(TITLE_AREA).count():
                return True
        except Exception:
            pass
    return False


def _find_tab(context: BrowserContext, test) -> Page | None:
    """**이미 열려 있는** 탭 중에서 찾는다.

    ⚠️ 이게 없어서 탭을 두 번 띄웠다. 눌러서 열렸는데도 "새로 생긴 탭" 만 보고
    못 찾았다고 판단해 ctrl+클릭을 또 했고, 그래서 같은 탭이 둘 생겼다.
    누르기 **전에도** 보고, 단을 내려가기 **전에도** 본다.
    """
    for page in list(context.pages):
        if page.is_closed():
            continue
        try:
            if test(page):
                return page
        except Exception:
            continue
    return None


def _settle(
    context: BrowserContext,
    test,
    timeout: float = 10.0,
    before: set | None = None,
    log: LogFn | None = None,
) -> Page | None:
    """그런 탭이 생길 때까지 기다린다. 새 탭이든 같은 탭이 변한 것이든.

    ⚠️ **새 탭이 떴으면 더 기다린다.** 네이버 바로가기는 누르면 새 탭이 먼저 뜨고,
    그 탭이 중간 주소를 거쳐 블로그로 간다. 그 사이에 주소만 보고 "안 열렸다" 고
    판단해서, 이미 열려 있는데도 ctrl+클릭으로 또 열곤 했다. 새 탭이 보이면
    그게 우리가 연 탭이니, 자리 잡을 때까지 기다리는 게 맞다.
    """
    deadline = time.time() + timeout
    waited_for_new = False
    while True:
        for page in list(context.pages):
            if page.is_closed():
                continue
            try:
                page.wait_for_load_state("domcontentloaded", timeout=2000)
            except Exception:
                pass
            try:
                if test(page):
                    return page
            except Exception:
                continue

        # 새 탭이 떴는데 아직 거기가 아니면, 한 번만 더 넉넉히 기다린다
        if before is not None and not waited_for_new:
            fresh = [pg for pg in context.pages if pg not in before and not pg.is_closed()]
            if fresh:
                waited_for_new = True
                deadline = max(deadline, time.time() + 20)
                if log:
                    where = ", ".join((pg.url or "about:blank")[:50] for pg in fresh)
                    log(f"     새 탭이 떴습니다. 자리 잡을 때까지 기다립니다: {where}")

        if time.time() >= deadline:
            return None
        time.sleep(0.5)


def _blog_shortcut(page: Page, log: LogFn):
    """메인의 블로그 바로가기. 없으면 None (**순서로 고르지 않는다**)."""
    by_href = page.locator(SHORTCUT_HREF).first
    try:
        if by_href.count():
            return by_href
    except Exception:
        pass
    by_text = page.locator(SHORTCUT_LINK).filter(has_text=re.compile(r"^\s*블로그\s*$")).first
    try:
        if by_text.count():
            log("     주소로는 못 찾아 글자로 찾았습니다")
            return by_text
    except Exception:
        pass
    return None


def _close_extra(context: BrowserContext, test, keep: Page, log: LogFn) -> None:
    """같은 곳을 가리키는 탭이 여럿이면 **하나만 남긴다.**

    눌러서 열렸는데 늦게 잡히면 다음 단이 또 열어서 같은 탭이 둘 생긴다
    (실측에서 블로그 홈이 두 개 떴다). 다 끝난 뒤 치운다.
    """
    closed = 0
    for page in list(context.pages):
        if page is keep or page.is_closed():
            continue
        try:
            if test(page):
                page.close()
                closed += 1
        except Exception:
            continue
    if closed:
        log(f"     겹친 탭 {closed}개를 닫았습니다")


def _open_link(context: BrowserContext, page: Page, locator, label: str, test, log: LogFn) -> Page | None:
    """링크 하나를 **끝까지** 열어 본다. 도착한 탭, 아니면 None.

    단을 내려가기 전에 **이미 열렸는지 먼저 본다** — 안 그러면 같은 탭을 또 띄운다.
      1. 진짜 마우스로 클릭 (사람과 같은 길)
      2. ctrl+클릭 — 네이버가 평범한 클릭을 가로챌 때. 실측으로 이건 됐다
      3. 링크의 주소를 새 탭에서 직접 열기
    """
    before = set(context.pages)
    log(f"     {label} 누릅니다")
    if not human.click_locator(page, locator, label, log):
        try:
            locator.click(timeout=8000)
        except Exception as error:
            log(f"     평범한 클릭도 안 됐습니다 ({type(error).__name__})")
    got = _settle(context, test, timeout=12, before=before, log=log)
    if got is not None:
        _close_extra(context, test, got, log)
        return got

    log("     아직 안 열렸습니다. 새 탭으로 열어 봅니다 (ctrl+클릭)")
    try:
        locator.click(modifiers=["Control"], timeout=8000)
    except Exception as error:
        log(f"     ctrl+클릭도 안 됐습니다 ({type(error).__name__})")
    got = _settle(context, test, timeout=15, before=before, log=log)
    if got is not None:
        _close_extra(context, test, got, log)
        return got

    try:
        href = locator.get_attribute("href")
    except Exception:
        href = None
    if href:
        if href.startswith("/"):
            href = BLOG_HOME + href
        log(f"     그래도 안 갑니다. 주소로 엽니다: {href}")
        fresh = context.new_page()
        try:
            fresh.goto(href, wait_until="domcontentloaded")
            human.rest(1.2, 2.2)
            got = _settle(context, test, timeout=10, log=log) or fresh
            _close_extra(context, test, got, log)
            return got
        except Exception as error:
            log(f"     주소로도 못 갔습니다 ({type(error).__name__})")
            fresh.close()

    # 못 갔으면 **내가 연 탭들을 치운다** — 엉뚱한 탭이 쌓이지 않게
    leftover = [pg for pg in context.pages if pg not in before and not pg.is_closed()]
    for pg in leftover:
        try:
            pg.close()
        except Exception:
            pass
    if leftover:
        log(f"     열렸던 엉뚱한 탭 {len(leftover)}개를 닫았습니다")
    return None


def enter_blog_tab(context: BrowserContext, page: Page, log: LogFn = print) -> Page:
    """메인에서 **블로그 바로가기**를 누른다. 블로그 홈 탭을 돌려준다."""
    already = _find_tab(context, _is_blog_page)
    if already is not None:
        log(f"     이미 열린 블로그 탭을 씁니다: {_describe(already)}")
        human.focus_window(already)
        return already

    if NAVER_MAIN not in page.url:
        page.goto(NAVER_MAIN, wait_until="domcontentloaded")
        human.rest(1.2, 2.2)

    human.focus_window(page)
    link = _blog_shortcut(page, log)

    if link is None or not _visible(link, 8):
        # 바로가기는 그때그때 추천이 바뀐다. 없으면 **누르지 않고** 주소로 간다
        log("     바로가기에 블로그가 없습니다. 주소로 들어갑니다")
        page.goto(BLOG_HOME, wait_until="domcontentloaded")
        human.rest(1.5, 2.6)
        return page

    blog = _open_link(context, page, link, "블로그 바로가기", _is_blog_page, log)
    if blog is None:
        log("     주소로 들어갑니다")
        page.goto(BLOG_HOME, wait_until="domcontentloaded")
        human.rest(1.5, 2.6)
        return page
    log(f"     블로그 탭: {_describe(blog)}")
    human.focus_window(blog)
    human.rest(1.0, 2.0)
    return blog


def open_write(context: BrowserContext, page: Page, log: LogFn = print) -> Page | None:
    """블로그 홈에서 **글쓰기**를 누른다. 글쓰기 탭을 돌려준다."""
    already = _find_tab(context, _is_write_page)
    if already is not None:
        log(f"     이미 열린 글쓰기 탭을 씁니다: {_describe(already)}")
        human.focus_window(already)
        return already

    human.focus_window(page)
    write = _pick(page, MY_BLOG_MENU, "글쓰기", WRITE_INDEX, log)

    if not _visible(write, 15):
        log("     '글쓰기' 가 안 보입니다 (로그인이 풀렸을 수 있습니다)")
        return None

    editor = _open_link(context, page, write, "글쓰기", _is_write_page, log)
    if editor is None:
        log("     글쓰기 탭이 열리지 않았습니다")
        return None
    log(f"     글쓰기 탭: {_describe(editor)}")
    human.focus_window(editor)
    return editor


# ── 편집기 ───────────────────────────────────────────────
def _frame(page: Page, timeout: float = 30.0) -> Frame | None:
    """편집기가 들어 있는 `mainFrame` 을 기다린다."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        frame = page.frame(name=WRITE_FRAME)
        if frame is not None and frame.url and "about:blank" not in frame.url:
            return frame
        time.sleep(0.5)
    return None


def _doc_text(frame: Frame) -> str:
    """편집기 안의 글 전체. **적은 게 정말 들어갔는지 세는 데 쓴다.**"""
    try:
        return frame.locator("body").inner_text(timeout=3000) or ""
    except Exception:
        return ""


def _editor_report(frame: Frame, log: LogFn) -> None:
    """막혔을 때 편집기 속을 들여다본다. 다음 번에 선택자를 맞추려고 적어 둔다."""
    try:
        info = frame.evaluate(
            """() => ({
                components: document.querySelectorAll('.se-component-content').length,
                titleSection: document.querySelectorAll('.se-section-documentTitle').length,
                editables: Array.from(document.querySelectorAll('[contenteditable="true"]'))
                    .slice(0, 6).map(e => String(e.className || e.tagName).slice(0, 50)),
                focused: document.activeElement
                    ? String(document.activeElement.className || document.activeElement.tagName).slice(0, 50)
                    : null,
                textLen: (document.body.innerText || '').length,
            })"""
        )
        log(f"     [편집기 속] {info}")
    except Exception as error:
        log(f"     편집기 속을 못 읽었습니다 ({type(error).__name__})")


def _caret_in_image(frame: Frame) -> bool:
    """지금 커서가 **사진 블록 안**에 있는지.

    ⚠️ 거기서 `Enter` 를 치면 안 된다. 실측으로 사진 블록 안에서 엔터를 치면
    **그 블록이 둘로 쪼개져서** 사진이 한 장 더 생긴 것처럼 보였다(1장 → 2장).
    브라우저의 contenteditable 이 원래 그렇게 동작한다.
    """
    try:
        return bool(
            frame.evaluate(
                """() => {
                    const sel = getSelection();
                    if (!sel || !sel.anchorNode) return false;
                    const node = sel.anchorNode.nodeType === 1
                        ? sel.anchorNode : sel.anchorNode.parentElement;
                    return !!(node && node.closest('.se-component.se-image'));
                }"""
            )
        )
    except Exception:
        return False


def _dismiss(page: Page, frame: Frame, log: LogFn, wait: float = 1.0) -> None:
    """끼어드는 것들을 치운다. **있을 때만** 누른다.

    ⚠️ **"작성 중인 글이 있습니다" 창이 제일 중요하다.** 임시저장 글이 있는 계정에서만
    뜨는데, 뜨면 그 창이 화면을 덮어서 **그 뒤로 누르는 것도 치는 것도 전부 막힌다.**
    (내 시험 계정은 임시저장이 0개라 이 창을 못 봤고, 그래서 못 잡았다.)
    그래서 들어가자마자는 `wait` 를 길게 줘서 뜰 때까지 기다렸다 치운다.

    옛 프로그램은 이걸 끝없는 `while True` 안에서 계속 눌렀다. 여기서는 정해진
    시간 안에서만, 더 안 뜰 때까지 돌린다.
    """
    targets = (
        (DRAFT_CANCEL, "작성 중인 글 안내 취소"),
        (HELP_CLOSE, "도움말 닫기"),
        (IMG_ERROR_CONFIRM, "사진 오류 확인"),
    )
    deadline = time.time() + max(wait, 0.5)
    seen_any = False
    while True:
        hit = False
        for selector, name in targets:
            box = frame.locator(selector).first
            try:
                if box.count() and box.is_visible(timeout=800):
                    log(f"     {name}")
                    _click(page, box, name, log)
                    hit = seen_any = True
            except Exception:
                continue
        if hit:
            continue  # 하나 치웠으면 또 떴는지 다시 본다
        if time.time() >= deadline:
            break
        time.sleep(0.5)

    # 그래도 덮고 있는 게 남았는지 본다 — 남아 있으면 그 뒤가 전부 막힌다
    try:
        left = frame.locator(".se-popup, .se-dialog").filter(visible=True).count()
    except Exception:
        left = 0
    if left:
        log(f"     !! 아직 덮고 있는 창이 {left}개 있습니다. 누르는 게 막힐 수 있습니다")
        _popup_report(frame, log)
    elif not seen_any:
        log("     끼어든 창 없음")


def _popup_report(frame: Frame, log: LogFn) -> None:
    """덮고 있는 창이 무엇인지 적어 둔다 — 버튼 글자까지."""
    try:
        info = frame.evaluate(
            """() => Array.from(document.querySelectorAll('.se-popup, .se-dialog'))
                .filter(e => e.offsetParent !== null)
                .slice(0, 3)
                .map(e => ({
                    cls: String(e.className).slice(0, 60),
                    text: (e.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 80),
                    buttons: Array.from(e.querySelectorAll('button'))
                        .map(b => ((b.innerText || '').trim() + '|' + String(b.className).slice(0, 40)))
                        .slice(0, 5),
                }))"""
        )
        log(f"     [덮고 있는 창] {info}")
    except Exception as error:
        log(f"     덮고 있는 창을 못 읽었습니다 ({type(error).__name__})")


def _type(page: Page, frame: Frame, text: str, label: str, log: LogFn) -> bool:
    """글자를 **한 자씩 친다.** 옛 프로그램의 `keyboard.write(delay=0.05)` 와 같은 길.

    ⚠️ 붙여넣기(ctrl+v)가 아니다. 그건 pyautogui 가 운영체제에서 **앞에 있는 창**
    으로 보내는 것이라, 창이 뒤로 밀려 있으면 글이 하나도 안 들어갔다. 브라우저가
    직접 치게 하면 창이 어디 있든 들어간다. 사람 흉내도 한 자씩 치는 쪽이 더 낫다.

    치고 나서 **글 길이가 늘었는지 확인한다** — 안 늘었으면 커서가 글에 없는 것이다.
    """
    before = _doc_text(frame)
    try:
        page.keyboard.type(text, delay=TYPE_DELAY)
    except Exception as error:
        log(f"     {label}: 치지 못했습니다 ({type(error).__name__})")
        return False
    human.rest(0.4, 1.0)

    # ⚠️ **글자가 있는지로 본다. 길이로 보면 안 된다.** 편집기 글에는 도구줄 글자가
    #    같이 섞여 들어와서(실측 374자), 적은 글이 자리 안내 글("제목")을 밀어내면
    #    길이가 안 늘 수 있다. 실제로 제목이 멀쩡히 들어갔는데 "안 들어갔다" 고
    #    보고 글쓰기를 접었다.
    after = _doc_text(frame)
    if text in after or len(after) > len(before):
        return True

    log(f"     {label}: 글자가 들어가지 않았습니다 (글 {len(before)}자 → {len(after)}자)")
    _editor_report(frame, log)
    return False


def _focus_is_editable(frame: Frame) -> bool:
    """지금 커서가 **글 넣을 수 있는 자리**에 있는지.

    ⚠️ **스마트에디터는 `contenteditable` 로 글을 받지 않는다.** 실측으로 글 블록을
    누른 뒤 `document.activeElement` 는 `<iframe id="input_buffer…">` 였고
    `isContentEditable` 은 false 였다 — 숨은 iframe 으로 키를 받아서 편집기가
    직접 그린다. 이걸 모르고 "글 자리가 아니다" 로 보고 글쓰기를 접었던 것이
    **글이 하나도 안 써진** 이유다. 그 iframe 도 글 자리로 센다.
    """
    try:
        return bool(
            frame.evaluate(
                """() => {
                    const node = document.activeElement;
                    if (!node) return false;
                    if (node.isContentEditable) return true;
                    const tag = node.tagName;
                    if (tag === 'INPUT' || tag === 'TEXTAREA') return true;
                    // 스마트에디터가 키를 받는 숨은 iframe
                    if (tag === 'IFRAME' && /input_buffer/i.test(node.id || '')) return true;
                    return false;
                }"""
            )
        )
    except Exception:
        return False


def _click_into(page: Page, frame: Frame, box, label: str, log: LogFn) -> bool:
    """그 칸을 누르고 **커서가 정말 들어갔는지 확인한다.**

    ⚠️ `.se-component-content` 는 글을 감싸는 **틀**이다. 가운데를 눌러도 여백에
    꽂히면 커서가 안 들어가고, 그 뒤로 치는 글자가 전부 허공으로 간다
    (실측에서 본문이 이렇게 통째로 비었다). 그래서 세 단으로 내려간다.
      1. 그 칸을 누른다 (옛 프로그램과 같은 길)
      2. 커서가 안 들어갔으면 그 **안쪽** 글 자리를 누른다
      3. 그래도 안 되면 브라우저에게 커서를 넣게 한다
    """
    _click(page, box, label, log)
    if _focus_is_editable(frame):
        return True

    inner = box.locator('[contenteditable="true"], .se-text-paragraph').first
    try:
        if inner.count():
            log(f"     {label}: 커서가 안 들어가 안쪽을 누릅니다")
            _click(page, inner, f"{label} 안쪽", log)
            if _focus_is_editable(frame):
                return True
    except Exception:
        pass

    for target in (inner, box):
        try:
            if not target.count():
                continue
            target.evaluate(
                """(node) => {
                    const spot = node.isContentEditable
                        ? node : node.querySelector('[contenteditable="true"]');
                    if (spot) spot.focus();
                }"""
            )
            if _focus_is_editable(frame):
                log(f"     {label}: 커서를 직접 넣었습니다")
                return True
        except Exception:
            continue

    log(f"     {label}: 커서를 넣지 못했습니다")
    _editor_report(frame, log)
    return False


def _title_box(frame: Frame):
    """제목 칸. **첫 블록 안**의 제목 구역이다 (옛 프로그램과 같은 길)."""
    areas = frame.locator(COMPONENT)
    inner = areas.nth(TITLE_INDEX).locator(TITLE_AREA).first
    try:
        if inner.count():
            return inner
    except Exception:
        pass
    return areas.nth(TITLE_INDEX)


def _body_box(frame: Frame):
    """본문. 옛 프로그램의 `writeArea[1]`. 블록이 하나뿐이면 마지막 것."""
    areas = frame.locator(COMPONENT)
    try:
        if areas.count() > BODY_INDEX:
            return areas.nth(BODY_INDEX)
    except Exception:
        pass
    return areas.last


def ready_editor(page: Page, log: LogFn = print) -> Frame | None:
    """편집기를 **글 쓸 수 있는 상태**로 만든다.

    옛 프로그램의 순서를 그대로 옮겼다 — 첫 블록을 눌러 틀 안으로 들어가고,
    끼어드는 것들을 치우고, 제목 칸을 누른다. `while True` 와 F5 연타는 뺐다.
    """
    log(f"     글 쓸 탭: {_describe(page)}")
    if not _is_write_page(page):
        log("     !! 이 탭은 글쓰기 페이지로 보이지 않습니다")

    frame = _frame(page)
    if frame is None:
        names = ", ".join((f.name or "(이름 없음)") for f in page.frames)
        log(f"     편집기({WRITE_FRAME})를 찾지 못했습니다. 지금 주소: {page.url[:70]}")
        log(f"     이 탭의 프레임들: {names}")
        return None
    log(f"     {WRITE_FRAME} 안으로 들어왔습니다: {(frame.url or '')[:70]}")
    human.rest(1.5, 2.5)

    areas = frame.locator(COMPONENT)
    if not _visible(areas.first, 20):
        log(f"     글 블록({COMPONENT})이 안 보입니다")
        _editor_report(frame, log)
        return None
    try:
        log(f"     글 블록 {areas.count()}개를 찾았습니다")
    except Exception:
        pass

    # ⚠️ **누르기 전에 끼어든 창부터 치운다.** "작성 중인 글" 창이 떠 있으면
    #    그 아래를 아무리 눌러도 안 먹는다. 늦게 뜨므로 넉넉히 기다린다.
    _dismiss(page, frame, log, wait=8)

    # 옛 프로그램처럼 첫 블록을 눌러 틀 안으로 들어간다
    _click(page, areas.nth(TITLE_INDEX), "글 틀", log)
    _dismiss(page, frame, log, wait=2)
    _click_into(page, frame, _title_box(frame), "제목 칸", log)
    human.rest(1.0, 2.0)
    return frame


def insert_image(page: Page, frame: Frame, path, log: LogFn = print) -> bool:
    """사진 한 장을 본문에 넣는다.

    ⚠️ 파일 고르는 창은 **운영체제 창**이라 마우스로 다룰 수 없다. 옛 프로그램은
    경로를 붙여넣고 엔터를 쳤는데, 창이 늦게 뜨면 엉뚱한 데 글자가 꽂혔다.
    여기서는 Playwright 가 그 창을 가로채 파일을 직접 건넨다.
    """
    button = frame.locator(IMAGE_BUTTON).first
    if not _visible(button, 10):
        log(f"     사진 버튼({IMAGE_BUTTON})이 안 보입니다")
        return False

    had = frame.locator(IMAGE_BLOCK).count()
    log(f"     사진을 넣습니다: {path.name}")
    try:
        with page.expect_file_chooser(timeout=20000) as caught:
            if not human.click_locator(page, button, "사진 버튼", log):
                button.click(timeout=8000)
        caught.value.set_files(str(path))
    except Exception as error:
        log(f"     파일 고르는 창이 안 떴습니다 ({type(error).__name__})")
        return False

    # 올라가는 데 시간이 걸린다. 들어갔는지 **세어서** 확인한다
    deadline = time.time() + 40
    while time.time() < deadline:
        if frame.locator(IMAGE_BLOCK).count() > had:
            log("     사진이 들어갔습니다")
            human.rest(1.5, 2.5)
            _dismiss(page, frame, log)  # 올리다 터졌으면 확인 버튼이 뜬다
            return True
        time.sleep(0.8)

    log("     사진이 올라오지 않았습니다")
    _dismiss(page, frame, log)
    return False


def _center(page: Page, frame: Frame, log: LogFn) -> bool:
    """커서 자리를 **가운데 정렬**로 만든다. 이미 가운데면 건드리지 않는다.

    사진 뒤에 새로 생긴 줄은 정렬이 풀려 있을 수 있어서 문단마다 본다.
    ⚠️ **문단을 적은 뒤에 부른다.** 사진을 막 넣었을 때는 버튼이 아직 앞 문단의 정렬을
    보여줘서, 풀려 있는데도 가운데로 잘못 본다.
    ⚠️ 못 맞춰도 글쓰기를 접지 않는다 — 왼쪽으로 적힌 글이 안 적힌 글보다 낫다.
    """
    button = frame.locator(ALIGN_BUTTON).first
    option = frame.locator(ALIGN_OPTIONS).nth(ALIGN_CENTER_INDEX)
    for attempt in (1, 2, 3):
        if not _visible(button, 3):
            continue
        if frame.locator(ALIGN_CENTER).count():
            return True
        try:
            # 이미 펼쳐져 있을 때 또 누르면 접힌다
            if not _visible(option, 0.3):
                if attempt == 1:
                    _click(page, button, "정렬 버튼", log)
                else:
                    button.click(timeout=5000)  # 마우스가 빗나갔을 수 있어 브라우저에게 시킨다
            if _visible(option, 2):
                option.click(timeout=5000)
                frame.locator(ALIGN_CENTER).first.wait_for(state="attached", timeout=2000)
                return True
        except Exception as error:
            log(f"     가운데 정렬이 안 됐습니다 ({attempt}번째, {type(error).__name__})")
    log("     !! 가운데 정렬을 하지 못해 그대로 적습니다")
    return False


def _type_url(page: Page, frame: Frame, url: str, log: LogFn) -> bool:
    """주소만 적고 엔터. 링크로 바꾸는 건 편집기가 한다.

    편집기는 주소 아래에 미리보기 카드를 **조금 뒤에** 붙인다. 그 사이에 다음 글을 치면
    커서가 엉키므로, 붙을 때까지 기다렸다가 이어 쓴다. 카드는 그대로 둔다.
    """
    cards = frame.locator(LINK_CARD)
    had = cards.count()
    if not _type(page, frame, url, "링크", log):
        return False
    _center(page, frame, log)
    _key(page, "Enter")
    deadline = time.time() + 6
    while time.time() < deadline and cards.count() <= had:
        time.sleep(0.3)
    if cards.count() > had:
        human.rest(0.5, 1.0)
        if not _focus_is_editable(frame):
            # 카드가 커서를 가져갔다. 링크는 늘 글 맨 아래라 마지막 줄로 돌아가면 된다
            if not _click_into(page, frame, frame.locator(BODY_LINE).last, "본문 마지막 줄", log):
                return False
            _key(page, "End")
    return True


def _apply_link(page: Page, frame: Frame, text: str, url: str, log: LogFn) -> bool:
    """커서 바로 앞의 `text` 를 골라 링크를 건다. 주소 창이 열리고 닫힌 것까지 봐야 건 것이다.

    ⚠️ **링크 버튼을 한 번 눌러서는 주소 창이 안 열릴 때가 있다**(실측: 링크가 둘일 때 둘째).
    그래서 다시 골라서 다시 누른다. 옛 프로그램도 창이 닫힐 때까지 되풀이했다.
    """
    box = frame.locator(LINK_INPUT).first
    button = frame.locator(LINK_BUTTON).first
    apply = frame.locator(LINK_APPLY).first
    for attempt in range(1, 4):
        if not _visible(box, 0.3):
            _key(page, "ArrowRight")  # 고른 것을 풀고 글자 끝으로. 풀 게 없으면 글 끝이라 그대로다
            page.keyboard.down("Shift")
            try:
                for _ in text:
                    page.keyboard.press("ArrowLeft", delay=20)
            finally:
                page.keyboard.up("Shift")  # 눌린 채로 남으면 그 뒤 글자가 전부 어긋난다
            human.rest(0.3, 0.8)
            try:
                if attempt == 1:
                    _click(page, button, "링크 버튼", log)
                else:
                    button.click(timeout=5000)  # 마우스가 빗나갔을 수 있어 브라우저에게 시킨다
            except Exception as error:
                log(f"     링크 버튼을 누르지 못했습니다 ({type(error).__name__})")
        if not _visible(box, 3):
            log(f"     링크 주소 창이 안 열렸습니다 ({attempt}번째)")
            continue
        try:
            box.fill(url, timeout=5000)
            human.rest(0.3, 0.8)
            _click(page, apply, "링크 확인", log)
            box.wait_for(state="hidden", timeout=3000)
            return True
        except Exception as error:
            log(f"     링크 주소 창이 안 닫혔습니다 ({attempt}번째, {type(error).__name__})")
    if _visible(box, 0.3):
        _key(page, "Escape")  # 창이 남아 있으면 다음 글자가 주소 칸에 꽂힌다
    return False


def insert_link(
    page: Page, frame: Frame, text: str, url: str, log: LogFn = print, missed: list | None = None
) -> bool:
    """링크 한 줄. **둘 중 하나만 한다.**

    - `text` 가 비면: 주소를 적고 엔터
    - `text` 가 있으면: 글자를 적고 그 글자에 링크를 건다. **주소는 따로 적지 않는다**

    ⚠️ 링크를 못 걸어도 **글쓰기를 접지 않는다.** 여기까지 온 글을 버리면 같은 글을 처음부터
    또 쓴다. 로그에 남기고, 발행 전에 사람이 건다.
    """
    text = text.strip()
    log(f"     링크를 넣습니다: {(text or url)[:40]}")
    if not text:
        return _type_url(page, frame, url, log)
    if not _type(page, frame, text, "링크", log):
        return False
    _center(page, frame, log)
    if not _apply_link(page, frame, text, url, log):
        log(f"     !! '{text}' 에 링크를 걸지 못했습니다. 발행 전에 직접 걸어 주세요: {url}")
        if missed is not None:
            missed.append(text)
    _key(page, "ArrowRight")  # 고른 것을 풀고 글자 끝으로
    _key(page, "Enter")
    return True


def _back_to_body(page: Page, frame: Frame, log: LogFn) -> None:
    """사진을 넣은 뒤 **커서를 본문 끝으로** 되돌린다.

    사진을 넣으면 커서가 사진 설명 칸으로 가 있다. 그대로 치면 설명에 글이 들어간다.
    """
    # 사진 설명 칸에서 빠져나온다. 그러면 편집기가 **사진 바로 뒤**에 커서를 둔다
    _key(page, "Escape")

    # ⚠️ **블록을 눌러 커서를 되돌리지 않는다.** 실측에서 `Ctrl+End` 가 글 끝으로
    #    가지 않아(스마트에디터가 키를 직접 다룬다) 문단 순서가 뒤섞였다 —
    #    화면에 첫째 → 마지막 → 둘째 로 나왔다. 옛 프로그램도 사진 뒤에 되돌리는
    #    동작이 없었다. 편집기가 잡아 준 자리를 그대로 쓰는 게 맞다.


def write_post(
    page: Page, frame: Frame, title: str, blocks: list, images: dict, log: LogFn = print,
    missed: list | None = None,
) -> bool:
    """제목과 본문(글·사진 섞어서)을 적는다.

    ⚠️ **발행은 누르지 않는다.** 그건 `publish` 가 한다.
    걸지 못한 링크는 `missed` 에 담는다 — 빠진 채로 발행하지 않게 부르는 쪽이 본다.
    `blocks` 는 `[("text", "글"), ("image", "01"), ("link", ("글자", "주소")), ...]`, `images` 는 이름 → 파일 경로.
    `blank` 는 **빈 줄 하나**다 — 앞 블록이 이미 엔터를 쳤으므로 여기서 한 번 더 치면 한 줄 뜬다.
    """
    human.focus_window(page)
    _dismiss(page, frame, log, wait=3)  # 쓰기 직전에 한 번 더 — 덮고 있으면 다 막힌다

    # ── 제목 ────────────────────────────────────────────
    if not _click_into(page, frame, _title_box(frame), "제목 칸", log):
        return False
    log(f"     제목을 적습니다: {title}")
    if not _type(page, frame, title, "제목", log):
        return False
    human.rest(0.8, 1.6)

    # ── 본문 ────────────────────────────────────────────
    if not _click_into(page, frame, _body_box(frame), "본문", log):
        return False
    human.rest(0.6, 1.2)

    after_image = False
    for kind, value in blocks:
        if kind == "text":
            log(f"     글을 적습니다: {value[:20]}...")
            if not _type(page, frame, value, "본문", log):
                return False
            # 사진 바로 뒤의 글이 사진 설명 칸에 들어갔으면 그대로 발행하지 않는다
            if after_image and frame.locator(IMAGE_BLOCK).filter(has_text=value).count():
                log("     글이 본문이 아니라 사진 설명 칸에 들어갔습니다")
                return False
            _center(page, frame, log)
            _key(page, "Enter")  # 옛 프로그램도 한 줄 적고 엔터를 쳤다
        elif kind == "blank":
            _key(page, "Enter")  # 앞 블록의 엔터에 한 번 더 — 그래야 빈 줄이 생긴다
        elif kind == "image":
            path = images.get(value)
            if path is None:
                log(f"     사진 '{value}' 파일이 없습니다")
                return False
            if not insert_image(page, frame, path, log):
                return False
            _back_to_body(page, frame, log)
        elif kind == "link":
            if not insert_link(page, frame, *value, log=log, missed=missed):
                return False
        else:
            log(f"     모르는 종류입니다: {kind}")
            return False
        after_image = kind == "image"

    log("     다 적었습니다")
    return True


def is_published(page: Page) -> bool:
    """그 탭이 **발행된 글**을 보여주고 있는지. 편집기가 남아 있으면 아직이다."""
    try:
        return any(POST_URL.search(f.url) for f in page.frames) and not any(
            f.locator(PUBLISH_OPEN).count() for f in page.frames
        )
    except Exception:
        return False  # 화면이 넘어가는 중이다


def publish(
    page: Page, frame: Frame, log: LogFn = print, stopped: Callable[[], bool] = lambda: False
) -> bool | None:
    """발행을 누르고 **글이 올라간 것까지 본다.**

    올라갔으면 True, 마지막 발행을 안 눌렀으면 False, **눌렀는데 올라갔는지 모르면 None.**

    ⚠️ **마지막 '발행' 은 한 번만 눌린다.** 반응이 없다고 또 누르면 같은 글이 두 번 올라간다.
    마우스가 빗나갔는지는 버튼이 클릭을 받았는지로 가린다 — 못 받았을 때만 브라우저로 누른다.
    설정 창의 카테고리·공개 범위·태그는 건드리지 않는다(블로그에 정해 둔 기본값대로 올라간다).
    """
    human.focus_window(page)
    _dismiss(page, frame, log)
    confirm = frame.locator(PUBLISH_CONFIRM).first
    log("     발행을 누릅니다")
    for attempt in (1, 2, 3):
        # 이미 열려 있을 때 또 누르면 닫힌다
        if _visible(confirm, 0.3):
            break
        button = frame.locator(PUBLISH_OPEN).first
        try:
            if attempt == 1:
                _click(page, button, "발행", log)
            else:
                button.click(timeout=5000)
        except Exception as error:
            log(f"     발행 버튼을 누르지 못했습니다 ({type(error).__name__})")
        if _visible(confirm, 4):
            break
        log(f"     발행 설정 창이 안 열렸습니다 ({attempt}번째)")
    else:
        return False
    human.rest(1.5, 2.5)
    if stopped():
        return False

    try:
        confirm.evaluate(
            "el => { el.dataset.zzHit = ''; el.addEventListener('click', () => { el.dataset.zzHit = '1' }, true) }"
        )
    except Exception as error:
        log(f"     발행 확인 버튼을 다루지 못했습니다 ({type(error).__name__})")
        return False
    log("     설정 창의 발행을 누릅니다")
    if not human.click_locator(page, confirm, "발행 확인", log) or _missed_click(confirm):
        try:
            # 누른 뒤 화면이 넘어가는 것까지 기다리지 않는다. 올라갔는지는 아래에서 본다
            confirm.click(timeout=5000, no_wait_after=True)
        except Exception as error:
            log(f"     발행 확인 버튼을 누르지 못했습니다 ({type(error).__name__})")

    deadline = time.time() + 40
    while time.time() < deadline:
        if is_published(page):
            log(f"     발행됐습니다: {next((f.url for f in page.frames if POST_URL.search(f.url)), page.url)}")
            return True
        page.wait_for_timeout(500)
    log("     발행됐는지 확인하지 못했습니다")
    return None


def _missed_click(button) -> bool:
    """방금 누른 것이 빗나갔나. **버튼이 그대로 있고 클릭을 못 받았을 때만** 그렇다고 본다."""
    try:
        return button.count() > 0 and button.get_attribute("data-zz-hit", timeout=1000) == ""
    except Exception:
        return False  # 사라졌다 — 눌려서 넘어가는 중이다


def go_write(context: BrowserContext, page: Page, log: LogFn = print) -> tuple[Page, Frame] | None:
    """메인 → 블로그 → 글쓰기 → 제목 칸까지 한 번에.

    끝나면 `(글쓰기 탭, mainFrame)`. 어디서든 막히면 None — 그때는 부르는 쪽이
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

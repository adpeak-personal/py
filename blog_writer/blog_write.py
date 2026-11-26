"""네이버 메인 → **블로그 탭 → 글쓰기** 까지.

로그인이 끝나면 PC 화면에 있다. 거기서 사람이 하는 길을 그대로 간다.

    www.naver.com → 블로그(바로가기) → 글쓰기 → 편집기

주소를 바로 치고 들어가지 않는 이유: 로그인에서 보호조치가 걸리는 게 "너무 빠르고
사람 같지 않다" 였다. 같은 이유로 여기서도 **보이는 것을 진짜 마우스로 누른다.**

⚠️ **네이버의 이 링크들은 평범한 왼쪽 클릭을 가로챈다.** 실측에서 보이는 자리를
   정확히 눌러도(가린 것도 없고 `elementFromPoint` 도 그 링크였다) 아무 일도
   일어나지 않았고, **ctrl+클릭은 됐다.** 그래서 누르는 일은 전부 `_open_link` 로
   묶어서 클릭 → ctrl+클릭 → 주소 순으로 내려간다. 사람도 링크를 새 탭으로 열 때
   ctrl+클릭을 하므로 어색한 동작은 아니다.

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
# 배포할 때마다 바뀔 수 있다 — 그래서 이것만 믿지 않고 주소·제목 칸과 같이 본다
WRITE_LOGO = ".logo__xhwq4"
TITLE_AREA = ".se-section-documentTitle"
BODY_AREA = ".se-component-content"
# 처음 들어가면 뜨는 도움말 패널
HELP_CLOSE = ".se-help-panel-close-button"
# "작성 중인 글이 있습니다" — 불러오지 않는다(취소)
DRAFT_CANCEL = ".se-popup-button-cancel"


def _visible(locator, timeout: float = 15.0) -> bool:
    try:
        locator.wait_for(state="visible", timeout=int(timeout * 1000))
        return True
    except Exception:
        return False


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
      3. `mainFrame` 안에 제목 칸이 있다 (제일 확실하다)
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
            if frame.locator(TITLE_AREA).count():
                return True
        except Exception:
            pass
    return False


def _find_tab(context: BrowserContext, test, log: LogFn = None) -> Page | None:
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


def _settle(context: BrowserContext, test, timeout: float = 10.0) -> Page | None:
    """그런 탭이 생길 때까지 기다린다. 새 탭이든 같은 탭이 변한 것이든."""
    deadline = time.time() + timeout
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
        if time.time() >= deadline:
            return None
        time.sleep(0.5)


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


def _open_link(context: BrowserContext, page: Page, locator, label: str, test, log: LogFn) -> Page | None:
    """링크 하나를 **끝까지** 열어 본다. 도착한 탭, 아니면 None.

    단을 내려가기 전에 **이미 열렸는지 먼저 본다** — 안 그러면 같은 탭을 또 띄운다.
      1. 진짜 마우스로 클릭 (사람과 같은 길)
      2. ctrl+클릭 — 네이버가 평범한 클릭을 가로챌 때. 실측으로 이건 됐다
      3. 링크의 주소를 새 탭에서 직접 열기
    """
    log(f"     {label} 누릅니다")
    if not human.click_locator(page, locator, label, log):
        try:
            locator.click(timeout=8000)
        except Exception as error:
            log(f"     평범한 클릭도 안 됐습니다 ({type(error).__name__})")
    got = _settle(context, test, timeout=10)
    if got is not None:
        return got

    log("     아직 안 열렸습니다. 새 탭으로 열어 봅니다 (ctrl+클릭)")
    try:
        locator.click(modifiers=["Control"], timeout=8000)
    except Exception as error:
        log(f"     ctrl+클릭도 안 됐습니다 ({type(error).__name__})")
    got = _settle(context, test, timeout=15)
    if got is not None:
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
            return _settle(context, test, timeout=10) or fresh
        except Exception as error:
            log(f"     주소로도 못 갔습니다 ({type(error).__name__})")
            fresh.close()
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
    link = _pick(page, SHORTCUT_LINK, "블로그", 0, log)

    if not _visible(link, 8):
        # 바로가기는 사람마다 다르게 추천된다. 없으면 주소로 간다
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

    ⚠️ 편집기는 `mainFrame` **안**이지만, 마우스 좌표는 **맨 위 창** 기준으로 재야
    한다. 그래서 `click_locator` 에 넘기는 페이지는 늘 `page`(편집기 탭)다.
    """
    log(f"     글 쓸 탭: {_describe(page)}")
    if not _is_write_page(page):
        log("     !! 이 탭은 글쓰기 페이지로 보이지 않습니다")

    frame = _frame(page)
    if frame is None:
        # 어느 프레임들이 있는지 적어 둔다 — 다음 번에 맞출 때 쓴다
        names = ", ".join((f.name or "(이름 없음)") for f in page.frames)
        log(f"     편집기({WRITE_FRAME})를 찾지 못했습니다. 지금 주소: {page.url[:70]}")
        log(f"     이 탭의 프레임들: {names}")
        return None
    log(f"     {WRITE_FRAME} 안으로 들어왔습니다: {(frame.url or '')[:70]}")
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

    if not _visible(frame.locator(TITLE_AREA).first, 15):
        log(f"     제목 칸({TITLE_AREA})이 안 보입니다")
        _editor_report(frame, log)
        return None

    # 껍데기가 아니라 **글이 실제로 들어가는 자리**를 누른다
    log("     제목 칸을 누릅니다")
    title = _editable(frame, TITLE_AREA)
    if not human.click_locator(page, title, "제목 칸", log):
        try:
            title.click(timeout=8000)
        except Exception as error:
            log(f"     제목 칸을 누르지 못했습니다 ({type(error).__name__})")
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


# ── 글 쓰기 ───────────────────────────────────────────────
# 위쪽 도구줄의 사진 버튼. 누르면 파일 고르는 창이 뜬다
IMAGE_BUTTON = ".se-image-toolbar-button"
# 본문에 들어간 사진 한 장 (들어갔는지 세어 본다)
IMAGE_BLOCK = ".se-component.se-image"


def _doc_text(frame: Frame) -> str:
    """편집기 안의 글 전체. **넣은 게 정말 들어갔는지 세는 데 쓴다.**"""
    try:
        return frame.locator("body").inner_text(timeout=3000) or ""
    except Exception:
        return ""


def _editable(frame: Frame, within: str):
    """그 구역 안의 **진짜 글 넣는 자리**를 찾는다.

    ⚠️ `.se-section-documentTitle` 같은 건 구역을 감싸는 껍데기다. 가운데를 눌러도
    여백에 꽂혀서 커서가 안 들어갈 수 있다. 글이 실제로 들어가는 건 그 안의
    `contenteditable` 요소라서, 클래스 이름 대신 그걸로 찾는다 — 네이버가
    클래스를 바꿔도 `contenteditable` 은 그대로다.
    """
    for selector in (f'{within} [contenteditable="true"]', f"{within} .se-text-paragraph", within):
        found = frame.locator(selector).first
        try:
            if found.count():
                return found
        except Exception:
            pass
    return frame.locator(within).first


def _editor_report(frame: Frame, log: LogFn) -> None:
    """막혔을 때 편집기 속을 들여다본다. 다음 번에 선택자를 맞추려고 적어 둔다."""
    try:
        info = frame.evaluate(
            """() => ({
                editables: Array.from(document.querySelectorAll('[contenteditable="true"]'))
                    .slice(0, 6).map(e => String(e.className || e.tagName).slice(0, 60)),
                hasTitleSection: !!document.querySelector('.se-section-documentTitle'),
                focused: document.activeElement
                    ? String(document.activeElement.className || document.activeElement.tagName).slice(0, 60)
                    : null,
                textLen: (document.body.innerText || '').length,
            })"""
        )
        log(f"     [편집기 속] {info}")
    except Exception as error:
        log(f"     편집기 속을 못 읽었습니다 ({type(error).__name__})")


def _key(page: Page, *keys: str) -> None:
    """엔터·Esc 처럼 **글 모양을 잡는 키**는 브라우저에게 직접 시킨다.

    ⚠️ pyautogui 는 운영체제에서 **앞에 있는 창**으로 키를 보낸다. 창이 뒤로
    밀려 있으면 엉뚱한 프로그램에 꽂힌다. 로그인 칸은 사람 흉내가 중요해서
    그 위험을 안고 갔지만, 글 쓰는 동안의 엔터는 흉내보다 **들어가는 게** 중요하다.
    """
    try:
        page.keyboard.press("+".join(keys))
    except Exception:
        pass
    human.rest(0.4, 1.0)


def _type_into(page: Page, frame: Frame, target, text: str, label: str, log: LogFn) -> bool:
    """그 자리에 글을 넣고 **정말 들어갔는지 확인한다.** 안 들어가면 다른 길로.

    1. 진짜 마우스로 누르고 클립보드 붙여넣기 (사람과 같은 길)
    2. 안 들어갔으면 브라우저에게 직접 넣게 한다 — pyautogui 는 창이 앞에
       없으면 글자를 엉뚱한 데 보내므로, 그때 글이 하나도 안 들어간다
    """
    before = len(_doc_text(frame))
    if target is not None:
        if not human.click_locator(page, target, label, log):
            try:
                target.click(timeout=8000)
            except Exception as error:
                log(f"     {label} 을 누르지 못했습니다 ({type(error).__name__})")
        human.rest(0.5, 1.2)

    human.paste_append(text)
    if len(_doc_text(frame)) > before:
        return True

    log(f"     붙여넣기가 안 먹었습니다 ({label}). 직접 넣어 봅니다")
    try:
        page.keyboard.insert_text(text)
    except Exception as error:
        log(f"     직접 넣기도 안 됐습니다 ({type(error).__name__})")
        _editor_report(frame, log)
        return False
    human.rest(0.4, 1.0)
    if len(_doc_text(frame)) > before:
        return True

    log(f"     글자가 들어가지 않았습니다 ({label})")
    _editor_report(frame, log)
    return False


def _body_target(frame: Frame):
    """본문에서 **커서를 되돌릴 자리.**

    ⚠️ 사진을 넣고 나면 커서가 글에서 빠져 있다(사진 버튼이 가져갔다). 그 상태로
    `Ctrl+End` → `Enter` 를 쳐도 아무 데도 안 꽂혀서, 다음 문단이 앞 문단 뒤에
    그대로 붙어 버린다. 그래서 **먼저 본문을 한 번 누른다.**

    사진 블록 안은 피한다 — 제목이 첫 글 자리라 본문은 뒤쪽에서 찾되,
    사진 블록에 들어가 있는 건 건너뛴다.
    """
    editables = frame.locator('[contenteditable="true"]')
    try:
        count = editables.count()
    except Exception:
        count = 0
    for index in range(count - 1, -1, -1):
        candidate = editables.nth(index)
        try:
            if not candidate.evaluate("e => !!e.closest('.se-component.se-image')"):
                return candidate
        except Exception:
            continue
    if count:
        return editables.last
    return frame.locator(BODY_AREA).last


def _caret_in_image(frame: Frame) -> bool:
    """지금 커서가 **사진 블록 안**에 있는지.

    ⚠️ 여기서 `Enter` 를 치면 안 된다. 실측으로 사진 블록 안에서 엔터를 치면
    **그 블록이 둘로 쪼개져서** 사진이 한 장 더 생긴 것처럼 보였다(1장 → 2장).
    브라우저의 contenteditable 이 원래 그렇게 동작한다. 사진 뒤에는 편집기가
    빈 문단을 하나 두므로, 그럴 때는 엔터 없이 그냥 적으면 된다.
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


def append_text(page: Page, frame: Frame, text: str, log: LogFn = print, new_line: bool = True) -> bool:
    """글 **맨 끝에** 한 문단 더 적는다. 들어갔는지 확인하고 돌려준다.

    ⚠️ `human.paste` 가 아니다. 편집기에서 `ctrl+a` 는 칸 하나가 아니라 글 전체를
    고르므로, 앞서 쓴 제목·사진이 통째로 날아간다.
    """
    human.focus_window(page)
    if new_line:
        _key(page, "Escape")  # 사진 설명 칸 같은 데서 빠져나온다
        # 커서를 본문으로 되돌린다 — 이걸 빼면 다음 문단이 앞 문단에 붙는다
        target = _body_target(frame)
        if not human.click_locator(page, target, "본문", log):
            try:
                target.click(timeout=8000)
            except Exception as error:
                log(f"     본문을 누르지 못했습니다 ({type(error).__name__})")
        human.rest(0.4, 1.0)
        _key(page, "Control", "End")  # 글 맨 끝으로
        # 사진 블록 안에서 엔터를 치면 그 블록이 쪼개진다. 그때는 치지 않는다
        if _caret_in_image(frame):
            log("     커서가 사진 안에 있어 엔터는 건너뜁니다")
        else:
            _key(page, "Enter")
    log(f"     글을 적습니다: {text[:20]}...")
    return _type_into(page, frame, None, text, "본문", log)


def insert_image(page: Page, frame: Frame, path, log: LogFn = print) -> bool:
    """사진 한 장을 본문에 넣는다.

    ⚠️ 파일 고르는 창은 **운영체제 창**이라 마우스로 다룰 수 없다. 옛 프로그램은
    경로를 붙여넣고 엔터를 쳤는데, 창이 늦게 뜨면 엉뚱한 데 글자가 꽂혔다.
    여기서는 Playwright 가 그 창을 가로채서 파일을 직접 건넨다(`expect_file_chooser`).
    사람 흉내가 깨지는 자리지만, 애초에 사람도 보지 못하는 창이다.
    """
    human.focus_window(page)
    button = frame.locator(IMAGE_BUTTON).first
    if not _visible(button, 10):
        log(f"     사진 버튼({IMAGE_BUTTON})이 안 보입니다")
        return False

    had = frame.locator(IMAGE_BLOCK).count()
    log(f"     사진을 넣습니다: {path.name}")
    try:
        with page.expect_file_chooser(timeout=20000) as caught:
            if not human.click_locator(page, button, "사진 버튼", log):
                button.click()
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
            return True
        time.sleep(0.8)
    log("     사진이 올라오지 않았습니다")
    return False


def write_post(
    page: Page, frame: Frame, title: str, blocks: list, images: dict, log: LogFn = print
) -> bool:
    """제목과 본문(글·사진 섞어서)을 적는다.

    ⚠️ **완료(발행)는 누르지 않는다.** 적은 상태로 둔다 — 사람이 보고 결정할 일이다.
    `blocks` 는 `[("text", "글"), ("image", "01"), ...]`, `images` 는 이름 → 파일 경로.

    한 칸이라도 **정말 들어갔는지 확인하고** 다음으로 간다. 안 들어간 채로 계속
    가면 사진만 몇 장 든 빈 글이 남는다.
    """
    human.focus_window(page)
    log(f"     제목을 적습니다: {title}")
    if not _type_into(page, frame, _editable(frame, TITLE_AREA), title, "제목", log):
        return False
    human.rest(0.8, 1.6)
    _key(page, "Enter")  # 제목 칸 → 본문

    need_newline = False
    for kind, value in blocks:
        if kind == "text":
            if not append_text(page, frame, value, log, new_line=need_newline):
                return False
        elif kind == "image":
            path = images.get(value)
            if path is None:
                log(f"     사진 '{value}' 파일이 없습니다")
                return False
            if not insert_image(page, frame, path, log):
                return False
        else:
            log(f"     모르는 종류입니다: {kind}")
            return False
        need_newline = True

    log("     다 적었습니다. **완료는 누르지 않습니다**")
    return True

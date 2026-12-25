"""순위가 확인된 검색 결과 하나만 열어 게시물 상태를 검사한다."""

import re
import time
from contextlib import suppress
from urllib.parse import urlsplit

from playwright.sync_api import Error as BrowserError, TimeoutError as BrowserTimeout

import pyautogui as pg
from scroll_chk import scroll_from_center

LABELS = {
    "ok": "정상", "deleted": "삭제", "private": "비공개", "login": "로그인 필요",
    "missing": "페이지 없음", "blocked": "접근 제한", "timeout": "시간 초과",
    "failed": "접속 실패", "unknown": "확인 불가",
}


# 일반 본문에 포함된 단어가 아니라 안내 화면의 문구를 기준으로 판정
def notice(text):
    text = " ".join(text.split())[:500]
    for state, pattern in (
        ("private", r"비공개(?:로 설정된| 처리된)? (?:게시글|게시물|글|포스트)|이웃에게만 공개"),
        ("deleted", r"삭제된 (?:게시글|게시물|글|포스트)|(?:게시글|게시물|글)이 삭제되었"),
        ("login", r"로그인이 필요|로그인 (?:후|하셔야) (?:이용|확인|접근|열람)"),
        ("blocked", r"접근이 제한|접근 권한이 없|자동입력방지|비정상적인 접근|권한이 없습니다"),
        ("missing", r"페이지를 찾을 수 없|존재하지 않는 (?:게시글|게시물|글|페이지)|없는 페이지입니다"),
    ):
        if re.search(pattern, text):
            return state
    return None


# 네이버 블로그 구형 PC 화면은 실제 글이 mainFrame 안에 있다.
def classify(page, code, expected, document_key, deadline):
    if code in (404, 410):
        return "missing"
    if code in (403, 429):
        return "blocked"
    if code == 401 or urlsplit(page.url).hostname == "nid.naver.com":
        return "login"
    if code and code >= 400:
        return "failed"
    frame = page.frame(name="mainFrame") or page.frame(name="cafe_main") or page.main_frame
    remaining = max(1, int((deadline - time.monotonic()) * 1000))
    frame.wait_for_load_state("domcontentloaded", timeout=remaining)
    body = frame.locator("body").inner_text(timeout=remaining).strip()
    message = notice(body) if len(body) < 700 else None
    if message:
        return message
    if not code or not 200 <= code < 300:
        return "unknown"
    final = document_key(page.url)
    if expected != final:
        return "unknown"
    if frame.locator('input[type="password"]:visible').count():
        return "login"
    parts = urlsplit(expected)
    is_post = parts.hostname in ("blog.naver.com", "m.blog.naver.com", "cafe.naver.com", "m.cafe.naver.com") and parts.path != "/"
    selector = ".se-main-container, #postViewArea, .post-view, .ArticleContentBox, .ContentRenderer, article"
    if not is_post:
        selector += ", main, [role=main], #content, #contents"
    content = frame.locator(selector).filter(visible=True)
    if content.count() and content.evaluate_all(
        "els => els.some(e => e.innerText.trim() || e.querySelector('img, video'))"
    ):
        return "ok"
    return "unknown"


# 새 탭과 현재 탭의 이동을 모두 감시하고 검사 후 검색 결과 화면으로 복귀
def check_link(page, anchor, href, document_key, timeout_ms=12000):
    original = page.url
    context = page.context
    opened, responses, dialogs = [], {}, []
    result = {"status": "unknown"}
    deadline = time.monotonic() + timeout_ms / 1000

    def on_popup(popup):
        opened.append(popup)

    # 새 탭의 첫 응답은 프레임 생성보다 빠를 수 있어 문서 주소로 연결
    def on_response(response):
        if response.request.is_navigation_request():
            responses[response.url.split("#", 1)[0]] = response.status

    def on_dialog(dialog):
        dialogs.append(dialog.message)
        dialog.dismiss()

    def on_failure(request):
        if request.is_navigation_request() and request.url == href:
            result["status"] = "failed"

    target = None
    try:
        parts = urlsplit(href)
        if parts.scheme not in ("https", "http") or parts.username or parts.password:
            return result
        if anchor.evaluate("a => a.href") != href:
            return result
        context.on("response", on_response)
        context.on("dialog", on_dialog)
        context.on("requestfailed", on_failure)
        page.on("popup", on_popup)
        anchor.click(timeout=min(timeout_ms, 4000), no_wait_after=True)
        while time.monotonic() < deadline:
            if result["status"] == "failed":
                break
            if dialogs:
                result["status"] = notice(dialogs[-1]) or "unknown"
                break
            target = opened[0] if opened else page
            if target.is_closed():
                break
            code = responses.get(target.url.split("#", 1)[0])
            if code:
                result["httpStatus"] = code
            if target.url not in ("about:blank", original) and code:
                state = classify(target, code, document_key(href), document_key, deadline)
                if state != "unknown":
                    result["status"] = state
                    break

            
            page.wait_for_timeout(200)
        else:
            result["status"] = "unknown" if result.get("httpStatus") else "timeout"
        if target is not None and not target.is_closed() and target.url not in ("about:blank", original):
            scroll_from_center(target, seconds=[15, 22])
    except BrowserTimeout:
        result["status"] = "timeout"
    except BrowserError:
        result["status"] = notice(dialogs[-1]) if dialogs else "failed"
        result["status"] = result["status"] or "unknown"
    finally:
        for source, event, handler in ((page, "popup", on_popup),
                                       (context, "response", on_response),
                                       (context, "requestfailed", on_failure),
                                       (context, "dialog", on_dialog)):
            with suppress(BrowserError, KeyError):
                source.remove_listener(event, handler)
        for popup in opened:
            with suppress(BrowserError):
                popup.close()
        if not page.is_closed() and page.url != original:
            with suppress(BrowserError):
                page.go_back(wait_until="domcontentloaded", timeout=6000)
            if page.url != original:
                with suppress(BrowserError):
                    page.goto(original, wait_until="domcontentloaded", timeout=6000)
    return result

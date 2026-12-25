"""Small browser actions shared with n_rank."""

import json
import math
import random
import re
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4


from contextlib import suppress
from playwright.sync_api import Error as BrowserError
from pygetwindow import PyGetWindowException


def _raise_window(window):
    """작업 창을 복원하고 잠시 맨 위에 표시한 뒤 기존 항상 위 설정을 유지한다."""
    from ctypes import WinDLL, wintypes as wt
    user = WinDLL("user32", use_last_error=True)
    hwnd = wt.HWND(window._hWnd)
    if user.IsIconic(hwnd):
        user.ShowWindowAsync(hwnd, 9)  # SW_RESTORE
        return
    user.SetWindowPos.argtypes = [wt.HWND, wt.HWND, wt.INT, wt.INT, wt.INT, wt.INT, wt.UINT]
    flags = 0x0001 | 0x0002 | 0x0010 | 0x0200  # 크기·좌표·소유 창 순서 유지
    pinned = user.GetWindowLongW(hwnd, -20) & 0x0008  # WS_EX_TOPMOST
    raised = False
    try:
        if not pinned:
            raised = user.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)
        user.BringWindowToTop(hwnd)
        user.SetForegroundWindow(hwnd)
    finally:
        if raised:
            user.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)


def _foreground_browser_window(page, pg):
    """작업 탭을 선택하고 표시 제목으로 정확히 일치하는 창만 활성화한다."""
    if page.is_closed():
        return None
    marker = f"rank-{uuid4().hex}"
    title = page.title()
    try:
        page.bring_to_front()
        page.evaluate("title => { document.title = title; }", marker)
        for attempt in range(20):
            windows = pg.getWindowsWithTitle(marker)
            if len(windows) == 1:
                window = windows[0]
                if not window.isMinimized and window.isActive:
                    if page.evaluate("document.hasFocus() && !document.hidden"):
                        return window
                if attempt % 4 == 0 and marker in window.title:
                    _raise_window(window)
                    page.bring_to_front()
            page.wait_for_timeout(100)
        return None
    finally:
        with suppress(BrowserError):
            page.evaluate("([id, old]) => { if (document.title === id) document.title = old; }",
                          [marker, title])


def scroll_from_center(page, seconds):
    """Scroll the foreground browser using the real desktop pointer and wheel."""
    if isinstance(seconds, list):
        if len(seconds) != 2 or not all(isinstance(value, (int, float)) and math.isfinite(value) for value in seconds):
            raise ValueError("스크롤 범위는 [최소, 최대] 숫자 두 개로 지정하세요.")
        minimum, maximum = seconds
        if not 0 <= minimum <= maximum:
            raise ValueError("스크롤 범위는 0 이상이며 최소 시간이 최대 시간 이하여야 합니다.")
        seconds = random.uniform(minimum, maximum)
    elif not isinstance(seconds, (int, float)) or not math.isfinite(seconds) or seconds < 0:
        raise ValueError("스크롤 시간은 0 이상의 초 단위 숫자여야 합니다.")
    import pyautogui as pg

    if seconds == 0:
        return
    try:
        window = _foreground_browser_window(page, pg)
        if window is None or not window.isActive:
            return
        pg.moveTo(*window.center, duration=0.35)
        end = monotonic() + seconds
        while (remaining := end - monotonic()) > 0:
            x, y = pg.position()
            if not window.isActive or not (window.left <= x < window.right and window.top <= y < window.bottom):
                return
            # On Windows PyAutoGUI passes the raw wheel delta: 120 units per notch.
            pg.scroll(-120 * random.randint(1, 3))
            remaining = end - monotonic()
            if remaining > 0:
                page.wait_for_timeout(min(random.uniform(2, 4), remaining) * 1000)
    except (PyGetWindowException, OSError, BrowserError):
        # 창 전환·종료 중의 선택적 스크롤 실패는 검사 결과에 영향을 주지 않는다.
        return


def click_search_result_and_back(page, seconds=10, *, timeout_ms=15000):
    """Open one organic search result, scroll it, and restore the search tab."""
    results_url = page.url
    origin = urlsplit(results_url)
    if origin.scheme != "https" or origin.hostname not in {"search.naver.com", "m.search.naver.com"} or origin.path != "/search.naver":
        raise ValueError("네이버 검색 결과 페이지를 먼저 열어 주세요.")

    results = page.locator(
        'a[data-heatmap-target=".link"]:not(:has(.sds-comps-text-type-body1)):visible, '
        'a.link_tit:visible, a.title_link:visible, a.total_tit:visible'
    )
    results.first.wait_for(state="visible", timeout=timeout_ms)
    for href, attribute in results.evaluate_all("(links) => links.map(link => [link.href, link.getAttribute('href')])"):
        target = urlsplit(href)
        host = target.hostname or ""
        excluded = ("map.naver.com", "place.naver.com", "naver.me", "veta.naver.com", "adcr.naver.com")
        if target.scheme == "https" and host and host != origin.hostname and not any(
            host == domain or host.endswith("." + domain) for domain in excluded
        ):
            break
    else:
        raise RuntimeError("이동할 수 있는 지도 이외의 검색 결과를 찾지 못했습니다.")

    link = results.and_(page.locator(f"a[href={json.dumps(attribute)}]")).first
    link.evaluate("element => element.target = '_self'", timeout=timeout_ms)
    try:
        link.click(timeout=timeout_ms)
        page.wait_for_url(lambda url: url != results_url, wait_until="domcontentloaded", timeout=timeout_ms)
        visited = page.url
        scroll_from_center(page, seconds)
        return visited
    finally:
        if page.url != results_url:
            page.go_back(wait_until="domcontentloaded", timeout=timeout_ms)
            if page.url != results_url:
                page.goto(results_url, wait_until="domcontentloaded", timeout=timeout_ms)


def click_news_and_back(page, *, timeout_ms=15000):
    """Read three public news articles, then restore the Naver search home."""
    home = page.url
    origin = urlsplit(home)
    if origin.scheme != "https" or origin.hostname not in {"www.naver.com", "m.naver.com"} or origin.path != "/":
        raise ValueError("네이버 메인 페이지를 먼저 열어 주세요.")

    visited = []
    try:
        page.goto("https://news.naver.com/", wait_until="domcontentloaded", timeout=timeout_ms)
        links = page.locator(
            'a[href^="https://n.news.naver.com/article/"]:visible, '
            'a[href^="https://n.news.naver.com/mnews/article/"]:visible'
        )
        links.first.wait_for(state="visible", timeout=timeout_ms)
        article_path = re.compile(r"/(?:mnews/)?article/(\d+/\d+)/?$")
        visited_ids = set()
        for _ in range(3):
            page.wait_for_timeout(random.uniform(3000, 5000))
            for href, attribute in links.evaluate_all("(links) => links.map(link => [link.href, link.getAttribute('href')])"):
                article = article_path.fullmatch(urlsplit(href).path)
                if article and article[1] not in visited_ids:
                    article_id = article[1]
                    break
            else:
                raise RuntimeError("네이버 뉴스에서 아직 보지 않은 기사를 찾지 못했습니다.")
            link = links.and_(page.locator(f"a[href={json.dumps(attribute)}]")).first
            link.evaluate("element => element.target = '_self'", timeout=timeout_ms)
            link.click(timeout=timeout_ms)
            page.wait_for_url(
                lambda url: urlsplit(url).hostname == "n.news.naver.com"
                and urlsplit(url).path.rstrip("/").endswith(f"/article/{article_id}"),
                wait_until="domcontentloaded",
                timeout=timeout_ms,
            )
            page.locator("#dic_area").wait_for(state="visible", timeout=timeout_ms)
            visited_ids.add(article_id)
            visited.append(page.url)

            scroll_from_center(page, 10)
            # scroll_from_center(page, [22, 35])
            if len(visited) < 3:
                page.go_back(wait_until="domcontentloaded", timeout=timeout_ms)
                links.first.wait_for(state="visible", timeout=timeout_ms)
    finally:
        page.goto(home, wait_until="domcontentloaded", timeout=timeout_ms)
        page.locator("#query:visible, #MM_SEARCH_FAKE:visible").first.wait_for(state="visible", timeout=timeout_ms)
    return visited

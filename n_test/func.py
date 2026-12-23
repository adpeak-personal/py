"""Small browser actions shared with n_rank."""

import json
import math
import random
import re
from time import monotonic
from urllib.parse import urlsplit
from uuid import uuid4


def _foreground_browser_window(page, pg):
    marker = f"n_test-{uuid4().hex}"
    title = page.title()
    page.evaluate("title => { document.title = title; }", marker)
    try:
        page.bring_to_front()
        deadline = monotonic() + 2
        while monotonic() < deadline:
            windows = pg.getWindowsWithTitle(marker)
            if len(windows) == 1:
                window = windows[0]
                if window.isMinimized:
                    window.restore()
                if not window.isActive:
                    try:
                        window.activate()
                    except Exception as error:
                        if not window.isActive:
                            raise RuntimeError("작업 중인 Chrome 창을 앞으로 가져오지 못했습니다.") from error
                if window.isActive:
                    return window
            page.wait_for_timeout(100)
        raise RuntimeError("화면에 표시된 작업 중인 Chrome 창을 찾지 못했습니다.")
    finally:
        page.evaluate("title => { document.title = title; }", title)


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
    window = _foreground_browser_window(page, pg)
    pg.moveTo(*window.center, duration=0.35)
    end = monotonic() + seconds
    while (remaining := end - monotonic()) > 0:
        x, y = pg.position()
        if not window.isActive or not (window.left <= x < window.right and window.top <= y < window.bottom):
            raise RuntimeError("Chrome 창에서 포커스나 마우스가 벗어나 스크롤을 중지했습니다.")
        # On Windows PyAutoGUI passes the raw wheel delta: 120 units per notch.
        pg.scroll(-120 * random.randint(1, 3))
        remaining = end - monotonic()
        if remaining > 0:
            page.wait_for_timeout(min(random.uniform(2, 4), remaining) * 1000)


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

"""Open only the Naver home page through the n_rank worker interface."""

import argparse
import re
from contextlib import ExitStack, nullcontext
from functools import partial
from threading import Event
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from playwright.sync_api import Error as BrowserError, sync_playwright

if __package__:
    from .func import click_news_and_back, click_search_result_and_back
    from .rank_client import Settings, Zzikko, ZzikkoError
else:
    from func import click_news_and_back, click_search_result_and_back
    from rank_client import Settings, Zzikko, ZzikkoError


class SlowLoad(Exception):
    pass


class AccessLimited(Exception):
    pass


class BrowserBatch(ExitStack):
    def __init__(self):
        super().__init__()
        self.page = None
        self.pages = {}

    def __exit__(self, *exc):
        try:
            return super().__exit__(*exc)
        finally:
            self.page = None
            self.pages.clear()


def document_key(url):
    parts = urlsplit(url)
    host = re.sub(r"^(www\.|m\.)", "", parts.hostname or "")
    path = unquote(parts.path).rstrip("/")
    query = parse_qs(parts.query)
    if host == "blog.naver.com" and path.lower() == "/postview.naver":
        blog = query.get("blogId", [""])[0]
        post = query.get("logNo", [""])[0]
        if blog and post:
            path, query = f"/{blog}/{post}", {}
    if host in {"blog.naver.com", "cafe.naver.com"} and re.fullmatch(r"/[^/]+/\d+", path):
        return host, path, ""
    return host, path, urlencode(sorted(query.items()), doseq=True)


def confirm_browser(device, *, log_ip, stop_event, tether=None):
    if stop_event.is_set():
        raise RuntimeError("중지 요청으로 브라우저 실행을 취소했습니다.")


def mobile_window(context, profile):
    return context.new_page()


def go_next(page, host, number):
    return False


def open_home(page, device, timeout_ms):
    home = "https://m.naver.com/" if device == "모바일" else "https://www.naver.com/"
    response = page.goto(home, wait_until="domcontentloaded", timeout=timeout_ms)
    if response and response.status in (403, 429):
        raise AccessLimited("네이버 메인 접근이 제한됐습니다.")
    if not response or not response.ok:
        raise RuntimeError("네이버 메인 페이지를 열지 못했습니다.")


def wait_for_manual_search(page):
    import pyautogui as pg

    page.bring_to_front()
    pg.alert("잠깐 대기! 네이버에서 키워드를 직접 검색해 주세요.", title="네이버 메인 테스트")
    page.wait_for_url(
        lambda url: urlsplit(url).hostname in {"search.naver.com", "m.search.naver.com"}
        and urlsplit(url).path == "/search.naver"
        and any(parse_qs(urlsplit(url).query).get("query", [])),
        wait_until="domcontentloaded",
        timeout=120000,
    )


def search_device(launch_browser, keyword, target, device, profile, tether=None, log_ip=None, *, batch):
    report = dict(device=device, page=1, position=None, count=0, link="", error="")
    profile = profile or {}
    if device == "모바일":
        report["mobileProfile"] = profile.get("name", "")
    try:
        page = batch.pages.get(device)
        if page is None or page.is_closed():
            browser = batch.enter_context(launch_browser())
            options = {"locale": "ko-KR"}
            if device == "모바일":
                options.update(is_mobile=True, has_touch=True, viewport={
                    "width": int(profile.get("width", 390)), "height": int(profile.get("height", 844)),
                })
                if profile.get("userAgent"):
                    options["user_agent"] = profile["userAgent"]
                if profile.get("scale"):
                    options["device_scale_factor"] = float(profile["scale"])
            context = batch.enter_context(browser.new_context(**options))
            page = mobile_window(context, profile) if device == "모바일" else context.new_page()
            open_home(page, device, 20000)
            click_news_and_back(page)
            wait_for_manual_search(page)
            click_search_result_and_back(page, 10)
            batch.pages[device] = page
        batch.page = page
        page.bring_to_front()
        report["link"] = page.url
    except (BrowserError, RuntimeError, AccessLimited) as error:
        report["error"] = str(error)[:200]
    return report


def search(launch_browser, keyword, url, profile, tether=None, log_ip=None, *, devices=("PC", "모바일"), batch=None):
    with (BrowserBatch() if batch is None else nullcontext(batch)) as current:
        return {"error": "", "rows": [
            search_device(launch_browser, keyword, url, device, profile, tether, log_ip, batch=current)
            for device in devices
        ]}


def api(session, base, path, payload, login=None):
    raise ZzikkoError("n_test에서는 관리 서버 API를 사용할 수 없습니다.")


def heartbeat(base, session, job, done, lost, say):
    return None


def run_task(launch_browser, base, session, job, stop, say, tether, log_ip, batch):
    report = {"error": "작업 취소", "rows": []} if stop.is_set() else search(
        launch_browser, job.get("keyword"), job.get("url"), job.get("mobileProfile"),
        devices=(job.get("device", "PC"),), batch=batch,
    )
    return {"token": job.get("token"), "report": report, "limited": False, "cancelled": stop.is_set()}


def watch_queue(launch_browser, base, session, device, login=None, *, once=False, stop=None, say=print, tether=None, max_jobs=None, log_ip=None, batch_limits=(1, 1)):
    stop_event = stop if stop is not None else Event()
    if stop_event.is_set() or max_jobs == 0:
        return
    with BrowserBatch() as batch:
        report = search(launch_browser, None, None, None, devices=(device or "PC",), batch=batch)
        row = report["rows"][0]
        if row["error"]:
            raise RuntimeError(row["error"])
        say(f"검색 결과 화면으로 복귀: {row['link']}")
        if not once:
            while batch.page and not batch.page.is_closed() and batch.page.context.browser.is_connected():
                if stop_event.wait(0.25):
                    break
                try:
                    batch.page.wait_for_timeout(1)
                except BrowserError:
                    if batch.page.is_closed() or not batch.page.context.browser.is_connected():
                        break
                    raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", choices=("PC", "모바일"), default="PC")
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    if args.headless:
        parser.error("실제 마우스 휠을 사용하므로 Chrome 창을 띄워야 합니다.")
    with sync_playwright() as playwright:
        launch_browser = partial(playwright.chromium.launch, channel=args.channel, headless=args.headless)
        watch_queue(launch_browser, None, None, args.device, once=args.once or args.headless)


if __name__ == "__main__":
    main()

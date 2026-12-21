"""Check public Naver search pages or process the zzikko admin queue."""

import argparse
import json
import os
import random
import re
import sys
from contextlib import ExitStack
from threading import Event
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

import requests

from playwright.sync_api import Error as BrowserError, sync_playwright

from blog_writer.config import Settings
from blog_writer.zzikko import Zzikko, ZzikkoError

MAX_PAGES = 9
RESULT_LINKS = (
    'a[data-heatmap-target=".link"]:not(:has(.sds-comps-text-type-body1)), '
    'a.link_tit, a.title_link, a.total_tit, a[data-nlog-area$=".tit"]'
)


def document_key(url):
    parts = urlsplit(url)
    host = re.sub(r"^(www\.|m\.)", "", parts.hostname or "")
    path = unquote(parts.path).rstrip("/")
    query = parse_qs(parts.query)
    if host == "blog.naver.com" and path.lower() == "/postview.naver":
        blog = query.get("blogId", [""])[0]
        post = query.get("logNo", [""])[0]
        if blog and post:
            path = f"/{blog}/{post}"
            query = {}
    if host in {"blog.naver.com", "cafe.naver.com"} and re.fullmatch(r"/[^/]+/\d+", path):
        return host, path, ""
    return host, path, urlencode(sorted(query.items()), doseq=True)


def pause_at_search_entry(device):
    import pyautogui as pg

    pg.alert("잠깐 대기!", title=f"네이버 순위 검사 · {device}")


def open_standby(browser):
    page = browser.new_page()
    page.set_content('<title>네이버 순위 검사</title><p>서버에서 새 검사 작업을 기다리는 중입니다.</p>')
    return page


def start_queue(browser, *, headless, pause):
    if not headless:
        open_standby(browser).bring_to_front()
    if pause:
        import pyautogui as pg

        pg.alert("잠깐 대기!", title="네이버 순위 검사 · 작업 시작")
    print("서버 연결 완료. 검사 작업을 기다리는 중입니다.", flush=True)


def search_device(browser, keyword, target, device, profile, on_entry=None, pages=None):
    options = {"locale": "ko-KR"}
    host = "search.naver.com"
    if device == "모바일":
        host = "m.search.naver.com"
        options.update(
            user_agent=profile["userAgent"],
            viewport={"width": profile["width"], "height": profile["height"]},
            device_scale_factor=float(profile["scale"]),
            is_mobile=True,
            has_touch=True,
        )
    report = dict(device=device, page=1, position=None, count=0, link="", error="")
    if device == "모바일":
        report["mobileProfile"] = profile["name"]
    try:
        with ExitStack() as cleanup:
            profile_key = tuple(profile[k] for k in ("name", "userAgent", "width", "height", "scale")) if device == "모바일" else ()
            cached_key, old_page = pages.get(device, (None, None)) if pages is not None else (None, None)
            page = old_page
            if page is None or page.is_closed() or cached_key != profile_key:
                context = browser.new_context(**options)
                if pages is None:
                    cleanup.enter_context(context)
                page = context.new_page()
                if pages is not None:
                    pages[device] = (profile_key, page)
            page.bring_to_front()
            if old_page is not None and old_page is not page:
                old_page.context.close()
            page.set_default_timeout(8000)
            url = f"https://{host}/search.naver?{urlencode({'query': keyword})}"
            response = page.goto(url, wait_until="load", timeout=20000)
            if not response or response.status >= 400:
                raise RuntimeError("네이버 검색 페이지를 열지 못했습니다.")
            page.wait_for_timeout(random.uniform(2000, 4000))
            if on_entry:
                on_entry(device)
            for number in range(1, MAX_PAGES + 1):
                visible = page.locator(RESULT_LINKS).filter(visible=True)
                empty = page.get_by_text(re.compile(r"검색결과가 없습니다|검색 결과가 없습니다")).filter(visible=True)
                visible.or_(empty).first.wait_for()
                links = visible.evaluate_all(
                    "(links) => links.map(a => a.href).filter(url => /^https?:/i.test(url))"
                )
                documents = dict.fromkeys(document_key(link) for link in links)
                report.update(page=number, count=len(documents))
                for position, key in enumerate(documents, 1):
                    if key[0] == target[0] and (not target[1] or key[1] == target[1]) and (
                        not target[2] or key[2] == target[2]
                    ):
                        report.update(position=position, link=page.url)
                        return report
                if number == MAX_PAGES or not documents:
                    break
                pagination = page.locator(".page_wrap, .sc_page").filter(visible=True)
                next_page = pagination.get_by_role(
                    "link", name=re.compile(rf"^{number + 1}\s*(?:페이지)?$")
                ).filter(visible=True).last
                if not next_page.count():
                    next_page = pagination.locator(f'a[href*="page={number + 1}&"]:visible').last
                if not next_page.count():
                    next_page = pagination.locator(
                        'a.btn_next:visible, button.btn_next:not([aria-disabled="true"]):visible'
                    ).last
                if not next_page.count():
                    break
                next_page.click()
                page.wait_for_url(
                    lambda url: urlsplit(url).hostname == host
                    and parse_qs(urlsplit(url).query).get("page") == [str(number + 1)],
                    wait_until="load",
                )
    except BrowserError:
        report["error"] = "검색 결과 또는 다음 페이지를 확인하지 못했습니다."
    except RuntimeError as error:
        report["error"] = str(error)
    return report


def search(browser, keyword, url, profile, on_entry=None, pages=None):
    target = document_key(url if "://" in url else "https://" + url)
    return {
        "error": "",
        "rows": [
            search_device(browser, keyword, target, device, profile, on_entry, pages)
            for device in ("PC", "모바일")
        ],
    }


def api(session, base, path, payload, login=None):
    url = f"{base.rstrip('/')}/api/v1/admin/rank{path}"
    response = session.post(url, json=payload, timeout=20, allow_redirects=False)
    if response.status_code == 401 and login:
        login()
        response = session.post(url, json=payload, timeout=20, allow_redirects=False)
    if response.status_code != 200:
        raise ZzikkoError(f"순위 검사 서버 요청 실패 ({response.status_code})")
    return response.json()


def watch_queue(browser, base, session, device, login=None, *, once=False, stop=None, say=print, on_entry=None):
    stop = stop if stop is not None else Event()
    pages = {}
    previous_mobile = None
    while not stop.is_set():
        claim = {"deviceName": device} if device else {"rotateMobile": True}
        if not device and previous_mobile:
            claim["previousMobileProfile"] = previous_mobile
        job = api(session, base, "/runner/claim", claim, login)["item"]
        if job:
            say(f"검사 중 #{job['id']} · {job['keyword']}")
            profile = job["mobileProfile"]
            previous_mobile = profile["name"]
            report = search(browser, job["keyword"], job["url"], profile, on_entry, pages)
            api(session, base, f"/runner/{job['id']}/result", {
                "token": job["token"],
                "report": report,
            }, login)
            say(f"검사 저장 완료 #{job['id']}")
        if once or stop.wait(10):
            if once and not job:
                say("현재 대기 중인 검사 작업이 없습니다.")
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keyword")
    parser.add_argument("--url")
    parser.add_argument("--device", help="모바일 기기 고정 (기본: 대기열에서는 순환, 단건에서는 Galaxy S24)")
    parser.add_argument("--server", default=os.getenv("ZZIKKO_RANK_SERVER"))
    parser.add_argument("--once", action="store_true", help="대기열에서 최대 한 건만 처리")
    parser.add_argument("--headless", action="store_true", help="브라우저 창 없이 실행")
    parser.add_argument("--pause", action="store_true", help="대기열 시작과 PC·모바일 첫 화면에서 확인을 기다림")
    parser.add_argument("--channel", default="chrome", help="chrome, msedge 또는 chromium")
    args = parser.parse_args()
    if args.pause and args.headless:
        parser.error("--pause는 브라우저 창을 띄울 때만 사용할 수 있습니다.")
    on_entry = pause_at_search_entry if args.pause else None
    session_token = os.getenv("ZZIKKO_RANK_SESSION")
    login = None
    if args.keyword or args.url:
        if not args.keyword or not args.url or args.server:
            parser.error("단건 검색에는 --keyword와 --url을 함께 지정하세요.")
    elif session_token:
        if not args.server:
            parser.error("ZZIKKO_RANK_SESSION을 사용하려면 --server를 지정하세요.")
        session = requests.Session()
        session.headers["Cookie"] = f"zzikko_session={session_token}"
    else:
        try:
            settings = Settings.load()
        except (OSError, ValueError) as error:
            parser.error(str(error))
        if args.server and args.server.rstrip("/") != settings.api_base:
            parser.error("자동 로그인 서버는 blog_writer/settings.json의 api_base와 같아야 합니다.")
        args.server = settings.api_base
        client = Zzikko(settings)
        session = client.session
        login = client.login
        try:
            login()
        except (requests.RequestException, ZzikkoError) as error:
            parser.exit(1, f"{error}\n")

    sys.stdout.reconfigure(encoding="utf-8")
    with sync_playwright() as playwright:
        with playwright.chromium.launch(channel=args.channel, headless=args.headless) as browser:
            if args.keyword:
                device_name = args.device or "Galaxy S24"
                device = playwright.devices.get(device_name)
                if not device or not device["is_mobile"]:
                    parser.error("Playwright 모바일 기기 이름을 지정하세요.")
                profile = {
                    "name": device_name,
                    "userAgent": device["user_agent"],
                    **device["viewport"],
                    "scale": device["device_scale_factor"],
                }
                print(json.dumps(search(browser, args.keyword, args.url, profile, on_entry), ensure_ascii=False))
                return
            start_queue(browser, headless=args.headless, pause=args.pause)
            watch_queue(
                browser, args.server, session, args.device, login,
                once=args.once, say=lambda line: print(line, flush=True), on_entry=on_entry,
            )


if __name__ == "__main__":
    main()

"""Check public Naver search pages or process the zzikko admin queue."""

import argparse
import json
import os
import re
import sys
import time
from urllib.parse import parse_qs, unquote, urlencode, urlsplit
from urllib.request import Request, urlopen

from playwright.sync_api import Error as BrowserError, sync_playwright

MAX_PAGES = 10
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


def search_device(browser, keyword, target, device, profile):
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
        with browser.new_context(**options) as context:
            page = context.new_page()
            page.set_default_timeout(8000)
            url = f"https://{host}/search.naver?{urlencode({'query': keyword})}"
            response = page.goto(url, wait_until="load", timeout=20000)
            if not response or response.status >= 400:
                raise RuntimeError("네이버 검색 페이지를 열지 못했습니다.")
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


def search(browser, keyword, url, profile):
    target = document_key(url if "://" in url else "https://" + url)
    return {
        "error": "",
        "rows": [search_device(browser, keyword, target, device, profile) for device in ("PC", "모바일")],
    }


def api(base, session, path, payload):
    request = Request(
        f"{base.rstrip('/')}/api/v1/admin/rank{path}",
        json.dumps(payload).encode(),
        {"Content-Type": "application/json", "Cookie": f"zzikko_session={session}"},
        method="POST",
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keyword")
    parser.add_argument("--url")
    parser.add_argument("--device", default="Galaxy S24", help="검색에 쓸 모바일 기기")
    parser.add_argument("--server", default=os.getenv("ZZIKKO_RANK_SERVER"))
    parser.add_argument("--once", action="store_true", help="대기열에서 최대 한 건만 처리")
    parser.add_argument("--channel", default="chrome", help="chrome, msedge 또는 chromium")
    args = parser.parse_args()
    session = os.getenv("ZZIKKO_RANK_SESSION")
    if args.keyword or args.url:
        if not args.keyword or not args.url or args.server:
            parser.error("단건 검색에는 --keyword와 --url을 함께 지정하세요.")
    elif not args.server or not session:
        parser.error("대기열 실행에는 --server와 ZZIKKO_RANK_SESSION이 필요합니다.")

    sys.stdout.reconfigure(encoding="utf-8")
    with sync_playwright() as playwright:
        with playwright.chromium.launch(channel=args.channel, headless=True) as browser:
            if args.keyword:
                device = playwright.devices.get(args.device)
                if not device or not device["is_mobile"]:
                    parser.error("Playwright 모바일 기기 이름을 지정하세요.")
                profile = {
                    "name": args.device,
                    "userAgent": device["user_agent"],
                    **device["viewport"],
                    "scale": device["device_scale_factor"],
                }
                print(json.dumps(search(browser, args.keyword, args.url, profile), ensure_ascii=False))
                return
            while True:
                job = api(args.server, session, "/runner/claim", {"deviceName": args.device})["item"]
                if job:
                    report = search(browser, job["keyword"], job["url"], job["mobileProfile"])
                    api(args.server, session, f"/runner/{job['id']}/result", {
                        "token": job["token"],
                        "report": report,
                    })
                    print(f"검사 저장 완료 #{job['id']}", flush=True)
                if args.once:
                    return
                time.sleep(10)


if __name__ == "__main__":
    main()

"""Check public Naver search pages or process the zzikko admin queue."""

import argparse
import random
from contextlib import ExitStack, nullcontext
import json
import os
import time
import re
import sys
import socket
from uuid import uuid4
from functools import partial
from threading import Event, Thread
from urllib.parse import urljoin, parse_qs, urlsplit

import requests

from playwright.sync_api import Error as BrowserError, TimeoutError as BrowserTimeout, sync_playwright

from rank_client import ServerBusy, Settings, Zzikko, ZzikkoError, raise_if_busy
from rank_link import LABELS, check_link

MAX_PAGES = 9
PRE_SEARCH_MS = 10000
FIRST_PAGE_MS = 6000
NEXT_PAGE_MS = 4000
DEVICE_GAP_SECONDS = 5
JOB_GAP_SECONDS = 5
RESULT_LINKS = (
    'a[data-heatmap-target=".link"]:not(:has(.sds-comps-text-type-body1)), '
    'a.link_tit, a.title_link, a.total_tit, a[data-nlog-area$=".tit"]'
)

"""Small browser actions shared with n_rank."""

import json

import random
import re
from urllib.parse import urlsplit

import pyautogui as pg

from scroll_chk import scroll_from_center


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
        # scroll_from_center(page, seconds)
        scroll_from_center(page, seconds=[15, 22])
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

            # scroll_from_center(page, 10)
            scroll_from_center(page, seconds=[15, 22])
            if len(visited) < 3:
                page.go_back(wait_until="domcontentloaded", timeout=timeout_ms)
                links.first.wait_for(state="visible", timeout=timeout_ms)
    finally:
        page.goto(home, wait_until="domcontentloaded", timeout=timeout_ms)
        page.locator("#query:visible, #MM_SEARCH_FAKE:visible").first.wait_for(state="visible", timeout=timeout_ms)
    return visited







# 등록한 URL과 검색 결과 링크가 같은 문서인지 비교할 수 있도록 주소를 정리
def document_key(url):
    # 브라우저가 도메인 뒤에 자동으로 붙이는 루트 슬래시만 허용한다.
    if re.fullmatch(r"https?://[^/?#]+", url):
        return url + "/"
    return url


# 크롬 실행 전에 현재 공인 IP를 로그와 팝업에 표시하고 사용자 확인을 기다림
def confirm_browser(device, *, log_ip, stop_event, tether=None):
    import pyautogui as pg

    if stop_event.is_set():
        raise RuntimeError("중지 요청으로 브라우저 실행을 취소했습니다.")
    message = log_ip(device)

    if tether is not None:
        tether.say(f"흠~~~~~~~~~~~~~~~~~~ 보자보자보야야야야")

    # pg.alert(f"{message}\n\n확인을 누르면 {device} Chrome을 실행합니다.",
    #          title=f"네이버 순위 검사 · {device} 실행 전")
    if stop_event.is_set():
        raise RuntimeError("중지 요청으로 브라우저 실행을 취소했습니다.")


# 선택한 모바일 기기의 화면 크기에 맞춰 크롬 창을 열고 표시 영역을 설정
def mobile_window(context, profile):
    # A Chrome popup can be narrower than a normal tabbed browser window.
    width, height = int(profile["width"]), int(profile["height"])
    opener = context.new_page()
    with context.expect_page(timeout=8000) as popup:
        opener.evaluate("""features => {window.open('about:blank', '_blank', features)}""",
                        f"popup,width={width},height={height},left=10,top=10")
    page = popup.value
    opener.close()
    cdp = context.new_cdp_session(page)
    cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True})
    # width/height zero follow the real window without a zoom transform.
    cdp.send("Emulation.setDeviceMetricsOverride", {
        "mobile": True, "deviceScaleFactor": float(profile["scale"]),
        "width": 0, "height": 0, "screenWidth": width, "screenHeight": height,
    })
    return page


# 검색 결과 하단에서 다음 페이지로 이동하고 더 이상 페이지가 없으면 False를 반환
def go_next(page, host, number):
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(450)
    # 링크가 현재 검색 사이트의 지정된 페이지 번호를 가리키는지 확인
    def matches(url):
        u = urlsplit(url)
        return (u.scheme == "https" and u.hostname == host and u.path == "/search.naver"
                and parse_qs(u.query).get("page") == [str(number)])
    links = page.locator('.page_wrap a[href], .sc_page a[href], .list_page a[href], a[data-nlog-area="pag.none.pag"]')
    for link in reversed(links.filter(visible=True).all()):
        href = urljoin(page.url, link.get_attribute("href") or "")
        if not matches(href):
            continue
        old = page.url
        try:
            link.click(timeout=3000)
            page.wait_for_url(matches, wait_until="domcontentloaded", timeout=10000)
        except BrowserError:
            if matches(page.url):
                page.wait_for_load_state("domcontentloaded")
            elif page.url == old:
                response = page.goto(href, wait_until="domcontentloaded", timeout=20000)
                if response and response.status in (403, 429):
                    raise AccessLimited("검색 서비스 접근 제한으로 중지합니다.")
                if not response or response.status >= 400 or not matches(page.url):
                    raise RuntimeError(f"{number}페이지 이동 실패")
            else:
                raise RuntimeError(f"{number}페이지 대신 다른 화면이 열렸습니다.")
        return True
    button = page.locator('.sc_page button.btn_next:visible:not([disabled]):not([aria-disabled="true"]), .page_wrap button.btn_next:visible:not([disabled]):not([aria-disabled="true"])').last
    if button.count():
        button.click(timeout=4000)
        page.wait_for_url(matches, wait_until="domcontentloaded", timeout=10000)
        return True
    if links.count() and not page.locator('.btn_next[disabled], .btn_next[aria-disabled="true"], .sc_page .btn_next.disabled, .page_wrap .btn_next.disabled').count():
        raise RuntimeError(f"{number}페이지 링크를 찾지 못했습니다.")
    return False


# 네이버 메인 접속시 12초 대기 하면서 인터넷 접속이 정상인지 체크
def open_home(page, device, timeout_ms):
    mobile = device == "모바일"
    home = "https://m.naver.com/" if mobile else "https://www.naver.com/"
    deadline = time.monotonic() + timeout_ms / 1000
    main = page.goto(home, wait_until="domcontentloaded", timeout=timeout_ms)
    if main and main.status in (403, 429):
        raise AccessLimited("네이버 메인 접근 제한으로 중지합니다.")
    if not main or not main.ok:
        raise RuntimeError("네이버 메인 페이지를 열지 못했습니다.")
    if re.search(r"자동입력방지|비정상적인 접근|비정상적인 검색", page.evaluate("document.body?.innerText.slice(0, 500) || ''")):
        raise AccessLimited("네이버 확인 화면이 표시돼 중지합니다.")
    remaining = int((deadline - time.monotonic()) * 1000)
    if remaining <= 0:
        raise BrowserTimeout("네이버 메인 로딩 시간 초과")
    selector = "#MM_SEARCH_FAKE:visible, #query:visible" if mobile else "#query:visible"
    page.locator(selector).first.wait_for(state="visible", timeout=remaining)


# 검색창을 열고 기존 검색어를 지운 뒤 새 키워드를 입력해 엔터로 검색
def submit_keyword(page, keyword, host):
    page.locator("#MM_SEARCH_FAKE:visible, #query:visible, input[name=query]:visible").first.click()
    field = page.locator("input[name=query]:visible:not([readonly]), textarea[name=query]:visible").first
    field.fill("")
    field.press_sequentially(keyword, delay=150)
    if field.input_value() != keyword:
        raise RuntimeError("입력한 검색어가 등록 키워드와 다릅니다.")
    # 검색창이 닫힐 때 생기는 주소 변경은 무시하고 실제 문서 응답을 기다림
    def is_result(response):
        request = response.request
        return (request.is_navigation_request() and request.frame == page.main_frame
                and not 300 <= response.status < 400)

    with page.expect_response(is_result, timeout=20000) as navigation:
        field.press("Enter")
    response = navigation.value
    if response.ok:
        page.wait_for_url(response.url, wait_until="domcontentloaded", timeout=20000)
        result = urlsplit(page.url)
        if result.hostname != host or parse_qs(result.query).get("query") != [keyword]:
            raise RuntimeError("요청한 키워드의 검색 결과가 열리지 않았습니다.")

        # pg.alert('검색 결과 제대로 열렸는지 잠깐 체크~~')
        click_search_result_and_back(page, seconds=10, timeout_ms=8000)
    return response


# 같은 기기와 라운드에서만 열린 페이지를 재사용하고, 묶음 종료 시 한꺼번에 닫음
class BrowserBatch(ExitStack):
    page = None

    # 이미 죽은 브라우저를 닫다가 난 오류로 작업기 전체가 멈추지 않게 한다.
    def __exit__(self, *details):
        try:
            return super().__exit__(*details)
        except BrowserError:
            return False


# PC 또는 모바일 한 기기에서 키워드를 검색하고 대상 URL의 페이지와 순위를 기록
def search_device(launch_browser, keyword, target, device, profile, tether=None, log_ip=None, *, batch, say=print):
    options = {"locale": "ko-KR"}
    host = "search.naver.com"
    if device == "모바일":
        host = "m.search.naver.com"
        options.update(
            user_agent=profile["userAgent"],
            no_viewport=True,
        )
    report = dict(device=device, page=1, position=None, count=0, link="", error="")
    if device == "모바일":
        report["mobileProfile"] = profile["name"]
    stage = "브라우저 열기"
    launch_options = {}
    if device == "모바일":
        launch_options["args"] = [f"--window-size={int(profile['width'])},{int(profile['height'])}"]
    if batch.page is None and log_ip:
        log_ip(device)
    try:
        if batch.page is None:
            browser = batch.enter_context(launch_browser(**launch_options))
            context = batch.enter_context(browser.new_context(**options))
            page = mobile_window(context, profile) if device == "모바일" else context.new_page()
            stage = "네이버 메인 열기"
            page.set_default_timeout(8000)
            try:
                open_home(page, device, 12000 if tether else 20000)
            except BrowserTimeout as error:
                if tether:
                    batch.close()
                    raise SlowLoad() from error
                raise RuntimeError("네이버 메인 검색창 준비 시간 20초 초과") from error
            stage = "검색 전 대기"
            page.wait_for_timeout(PRE_SEARCH_MS)
            if re.search(r"자동입력방지|비정상적인 접근|비정상적인 검색", page.locator("body").inner_text()[:500]):
                raise AccessLimited("네이버 확인 화면이 표시돼 중지합니다.")
            batch.page = page
        page = batch.page
        stage = "검색창 입력 및 첫 페이지 열기"


        say(f"검색 직전 기기: {device}")
        click_news_and_back(page, timeout_ms=8000)
        # pg.alert("기사 돌아보기 부분 잠깐 체크~~~")


        response = submit_keyword(page, keyword, host)
        if response and response.status in (403, 429):
            raise AccessLimited("검색 서비스 접근 제한으로 중지합니다.")
        if not response or response.status >= 400:
            raise RuntimeError("네이버 검색 페이지를 열지 못했습니다.")
        if re.search(r"자동입력방지|비정상적인 접근|비정상적인 검색", page.locator("body").inner_text()[:500]):
            raise AccessLimited("검색 서비스 확인 화면이 표시돼 중지합니다.")
        page.wait_for_timeout(FIRST_PAGE_MS)
        for number in range(1, MAX_PAGES + 1):
            stage = f"{number}페이지 결과 확인"
            if number > 1:
                page.wait_for_timeout(NEXT_PAGE_MS)
            visible = page.locator(RESULT_LINKS).filter(visible=True)
            empty = page.get_by_text(re.compile(r"검색결과가 없습니다|검색 결과가 없습니다")).filter(visible=True)
            visible.or_(empty).first.wait_for()
            links = visible.evaluate_all("(links) => links.map(a => a.href)")
            documents = {}
            for index, href in enumerate(links):
                if href.startswith(("https://", "http://")):
                    documents.setdefault(document_key(href), (index, href))
            report.update(page=number, count=len(documents))
            for position, key in enumerate(documents, 1):
                if key == target:
                    report.update(position=position, link=page.url)
                    index, href = documents[key]
                    # 링크 확인 오류로 이미 찾은 순위가 실패 처리되지 않도록 분리
                    try:
                        check = check_link(page, visible.nth(index), href, document_key)
                        
                    except Exception as error:
                        say(f"링크 확인 오류 · {type(error).__name__}")
                        check = {"status": "unknown"}
                    # 복귀하지 못한 탭에 다음 검색어를 입력하지 않도록 묶음을 종료
                    if page.is_closed() or page.url != report["link"]:
                        batch.page = None
                    report["linkCheck"] = check
                    say(f"{device} 링크 · {LABELS[check['status']]}")
                    return report
            if number == MAX_PAGES or not documents:
                break
            stage = f"{number + 1}페이지 이동"
            if not go_next(page, host, number + 1):
                break
    except BrowserError as error:
        report["error"] = f"{device} {stage} 실패 ({type(error).__name__})"
    except RuntimeError as error:
        report["error"] = str(error)
    return report


class SlowLoad(Exception):
    pass


class AccessLimited(Exception):
    pass


class TaskRejected(ZzikkoError):
    """만료됐거나 이미 끝난 작업. 이 작업만 버리고 다음 작업으로 넘어간다."""


# 지정된 기기별로 순위를 검사하고 메인 로딩이 지연되면 검사당 한 번만 재시도
def search(launch_browser, keyword, url, profile, tether=None, log_ip=None, *, devices=("PC", "모바일"), batch=None, say=print):
    target = document_key(url if "://" in url else "https://" + url)
    rows = []
    retried = False
    for device in devices:
        if rows:
            time.sleep(DEVICE_GAP_SECONDS)
        while True:
            try:
                with (nullcontext(batch) if batch is not None else BrowserBatch()) as current:
                    rows.append(search_device(launch_browser, keyword, target, device, profile,
                                              tether, log_ip, batch=current, say=say))
                break
            except SlowLoad:
                if retried:
                    raise RuntimeError("네이버 메인 검색창이 재시도 후에도 12초 안에 표시되지 않았습니다.")
                retried = True
                tether.say("네이버 메인 검색창 준비 12초 초과. Chrome 종료 후 한 번 재연결합니다.")
                tether.renew()
    return {"error": "", "rows": rows}


# 찍고 순위 관리 서버에 요청을 보내고 인증이 만료되면 재로그인 후 한 번 더 요청
def api(session, base, path, payload, login=None):
    url = f"{base.rstrip('/')}/api/v1/admin/rank{path}"
    response = session.post(url, json=payload, timeout=20, allow_redirects=False)
    if response.status_code == 401 and login:
        login()
        response = session.post(url, json=payload, timeout=20, allow_redirects=False)
    raise_if_busy(response)
    if response.status_code == 400:
        try:
            message = response.json()["message"]
        except (ValueError, KeyError, TypeError):
            message = "요청 거절"
        raise TaskRejected(f"{message} (400)")
    if response.status_code == 404 and path.startswith("/runner/v2/"):
        raise ZzikkoError("기기별 배정 API가 없습니다. 서버 주소와 배포 버전을 확인하세요.")
    if response.status_code != 200:
        raise ZzikkoError(f"순위 검사 서버 요청 실패 ({response.status_code})")
    return response.json()


# 끊어진 연결 풀만 비우고 로그인 쿠키와 작업 요청 ID·저장 토큰은 유지한다.
def retry_connection(session, send, *, stage, say, stop=None, max_attempts=None):
    say(stage)
    attempt, delay = 1, 2
    while True:
        try:
            result = send()
        except (ServerBusy, requests.Timeout, requests.ConnectionError, requests.exceptions.ChunkedEncodingError,
                requests.exceptions.JSONDecodeError) as error:
            if isinstance(error, ServerBusy):
                reason = str(error)
            elif isinstance(error, requests.exceptions.JSONDecodeError):
                reason = "서버 응답 형식 오류"
            elif isinstance(error, requests.exceptions.SSLError):
                reason = "보안 연결 실패"
            elif isinstance(error, requests.Timeout):
                reason = "응답 시간 초과"
            else:
                reason = "연결 끊김"
            if "10054" in str(error):
                reason += " (10054)"
            session.close()
            if max_attempts and attempt >= max_attempts:
                raise ZzikkoError(f"{stage} · {reason} · {attempt}회 실패") from error
            say(f"{stage} · {reason} {attempt}회 · {delay}초 후 재시도")
            if stop is None:
                time.sleep(delay)
            elif stop.wait(delay):
                return None
            attempt += 1
            delay = min(delay * 2, 10)
        else:
            if attempt > 1:
                say(f"{stage} · 연결 복구 완료")
            return result


def retry_rank_request(session, base, path, payload, login, *, stage, say, stop=None):
    return retry_connection(session, lambda: api(session, base, path, payload, login),
                            stage=stage, say=say, stop=stop)


# 재시도 중에 배정이 만료되면 새 요청 ID로 다시 받고, 묶음 이어받기였다면 묶음만 끝낸다.
def request_next_job(session, base, claim, login, say, stop):
    while True:
        request = dict(claim, requestId=str(uuid4()))
        try:
            return retry_rank_request(session, base, "/runner/v2/claim", request, login,
                                      stage="다음 작업 받는 중", say=say, stop=stop)
        except TaskRejected as error:
            if "continuation" in claim:
                say(f"작업 배정 거절 · {error}")
                return {"item": None}
            say(f"작업 배정 거절 · {error} · 10초 후 다시 요청")
            if stop.wait(10):
                return None


# 검사 중 30초마다 서버에 연결 상태를 알려 작업 점유를 연장하고 만료 여부를 확인
def heartbeat(base, session, job, done, lost, say):
    # A separate session avoids sharing mutable requests state across threads.
    with requests.Session() as client:
        client.headers.update(session.headers)
        client.cookies.update(session.cookies)
        while not done.wait(30):
            try:
                response = api(client, base, f"/runner/v2/{job['id']}/heartbeat", {"token": job["token"]})
                if not response["ok"]:
                    lost.set()
                    say("작업 점유가 만료되었습니다. 이전 결과는 저장하지 않습니다.")
                    return
            except (requests.RequestException, ZzikkoError, ValueError) as error:
                say(f"연결 확인 실패 · {type(error).__name__} · 30초 후 재확인")


# 배정받은 작업 한 건을 실행하면서 연결을 유지하고 서버에 보낼 결과를 구성
def run_task(launch_browser, base, session, job, stop, say, tether, log_ip, batch):
    done, lost = Event(), Event()
    thread = Thread(target=heartbeat, args=(base, session, job, done, lost, say), daemon=True)
    thread.start()

    # 브라우저 실행 전 확인 절차의 앞뒤로 중지 요청이나 작업 만료 여부를 확인
    def before_launch(device):
        if lost.is_set() or stop.is_set():
            raise RuntimeError("작업 취소")
        if log_ip:
            log_ip(device)
        if lost.is_set() or stop.is_set():
            raise RuntimeError("작업 취소")

    limited = False
    try:
        try:
            if tether and batch.page is None:
                tether.renew()
            report = search(launch_browser, job["keyword"], job["url"], job.get("mobileProfile"),
                            tether, before_launch, devices=(job["device"],), batch=batch, say=say)
        except AccessLimited as error:
            limited = True
            report = {"error": str(error)[:200], "rows": []}
        except (RuntimeError, BrowserError, OSError, ValueError) as error:
            report = {"error": str(error)[:200] or type(error).__name__, "rows": []}
        # 접근 제한은 점유가 만료됐어도 호출한 쪽에서 반드시 멈추도록 그대로 돌려준다.
        if lost.is_set() and not limited:
            raise TaskRejected("점유 만료")
        return {"token": job["token"], "report": report, "limited": limited,
                "cancelled": not limited and stop.is_set() and bool(report["error"])}
    finally:
        done.set()
        thread.join(timeout=1)


# 서버에서 작업을 받아 검사하고 결과를 저장한 뒤 다음 작업을 기다리는 과정 반복
def watch_queue(launch_browser, base, session, device, login=None, *, once=False, stop=None, say=print, tether=None, max_jobs=None, log_ip=None, batch_limits=(1, 1)):
    stop = stop if stop is not None else Event()
    worker = (os.getenv("ZZIKKO_RANK_WORKER") or socket.gethostname()).strip()[:80] or "worker"
    claim = {"worker": worker}
    if device:
        claim["deviceName"] = device
    completed = 0
    waiting = False
    while not stop.is_set():
        response = request_next_job(session, base, claim, login, say, stop)
        if response is None:
            return
        if response.get("paused"):
            say(f"전체 배정 중지 · {response['paused']} · 관리자에서 확인 후 재개하세요.")
            return
        job = response["item"]
        if job:
            waiting = False
            limit = 1 if once else random.randint(*batch_limits)
            if not response.get("supportsBatch") and batch_limits[1] > 1:
                say("서버가 묶음 검사를 지원하지 않아 한 건씩 검사합니다.")
                limit = 1
            follow = dict(claim, continuation={"device": job["device"], "round": job["round"]})
            if job["device"] == "모바일":
                follow["deviceName"] = job["mobileProfile"]["name"]
            with BrowserBatch() as batch:
                for index in range(limit):
                    say(f"[{index + 1}/{limit}] 라운드 {job['round']} · #{job['id']} · {job['keyword']} · {job['device']} 검사 중")
                    payload = None
                    try:
                        payload = run_task(launch_browser, base, session, job, stop, say, tether, log_ip, batch)
                        saved = retry_rank_request(session, base, f"/runner/v2/{job['id']}/result", payload, login,
                                                   stage=f"결과 저장 중 #{job['id']}", say=say, stop=stop)
                    except TaskRejected as error:
                        say(f"#{job['id']} 결과를 저장하지 못했습니다 · {error}")
                        if payload and payload["limited"]:
                            say(payload["report"]["error"])
                            return
                        say("서버가 이 작업을 다시 배정합니다. 다음 작업으로 넘어갑니다.")
                        break
                    if saved is None:
                        say(f"결과 저장 확인 중지 #{job['id']} · 서버 저장 여부를 확인하지 못했습니다.")
                        return
                    report = payload["report"]
                    if payload["limited"] or payload["cancelled"]:
                        say(report["error"])
                        return
                    row = report["rows"][0] if report["rows"] else {}
                    error = report["error"] or row.get("error")
                    if error:
                        say(f"검사 실패 #{job['id']} · {error}")
                    else:
                        message = f"{row['page']}쪽 {row['position']}위" if row["position"] else f"{row['page']}쪽까지 미발견"
                        say(f"{row['device']} · {message} · 검사 저장 완료 #{job['id']}")
                    completed += 1
                    if max_jobs is not None and completed >= max_jobs:
                        say(f"{completed}건 처리 후 중지합니다.")
                        return
                    if error or batch.page is None or index + 1 == limit:
                        time.sleep(3)
                        break
                    if stop.wait(JOB_GAP_SECONDS):
                        return
                    response = request_next_job(session, base, follow, login, say, stop)
                    if response is None:
                        return
                    if response.get("paused"):
                        say(f"전체 배정 중지 · {response['paused']}")
                        return
                    job = response["item"]
                    if not job:
                        say(f"같은 기기에서 배정 가능한 작업이 없어 {index + 1}건으로 마칩니다.")
                        break
            if not job:
                # 마지막 저장 뒤 이미 5초를 기다렸으므로 새 묶음은 바로 요청
                continue
        elif not waiting:
            say("현재 배정 가능한 검사가 없습니다." + ("" if once else " 10초마다 재확인합니다."))
            waiting = True
        if once or stop.wait(JOB_GAP_SECONDS if job else 10):
            return


# 명령줄 옵션을 읽고 단건 검색 또는 서버 작업 대기 모드로 실행
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--keyword")
    parser.add_argument("--url")
    parser.add_argument("--device", help="모바일 기기 고정 (기본: 대기열에서는 순환, 단건에서는 Galaxy S24)")
    parser.add_argument("--server", default=os.getenv("ZZIKKO_RANK_SERVER"))
    parser.add_argument("--once", action="store_true", help="대기열에서 최대 한 건만 처리")
    parser.add_argument("--headless", action="store_true", help="브라우저 창 없이 실행")
    parser.add_argument("--channel", default="chrome", help="chrome, msedge 또는 chromium")
    args = parser.parse_args()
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
            parser.error("자동 로그인 서버는 settings.json의 api_base와 같아야 합니다.")
        args.server = settings.api_base
        client = Zzikko(settings)
        session = client.session
        login = client.login
        try:
            retry_connection(session, login, stage="찍고 로그인 중", say=print, max_attempts=3)
        except (requests.RequestException, ZzikkoError) as error:
            parser.exit(1, f"{error}\n")

    sys.stdout.reconfigure(encoding="utf-8")
    with sync_playwright() as playwright:
        launch_browser = partial(playwright.chromium.launch, channel=args.channel, headless=args.headless)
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
            print(json.dumps(search(launch_browser, args.keyword, args.url, profile), ensure_ascii=False))
            return
        print("서버 연결 완료. 검사 작업을 기다리는 중입니다.", flush=True)
        watch_queue(
            launch_browser, args.server, session, args.device, login,
            once=args.once, say=lambda line: print(line, flush=True),
        )


if __name__ == "__main__":
    main()

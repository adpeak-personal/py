"""프로필마다 글쓰기 — IP 를 먼저 확인하고 돌린다.

흐름:
  1. 찍고에서 프로필(기대 IP) 과 계정을 받는다
  2. 브라우저로 **지금 밖에서 보이는 IP** 를 잰다
  3. 그 IP 가 기대 IP 인 프로필을 찾는다 — 없으면 멈춘다
  4. 그 프로필의 아이디를 차례로 연다 (아이디마다 IP 를 다시 잰다)
     로그인이 안 되어 있으면 **사람이 로그인할 때까지** 기다린다
  5. 다음 프로필 차례가 되면 VPN 을 바꾸라고 하고 기다린다

⚠️ **IP 가 맞지 않으면 네이버를 열지 않는다.** 엉뚱한 IP 로 한 번 로그인하면 그 계정이
   그 IP 에 묶여 버린다. 틀린 채로 도는 것보다 멈추는 게 낫다.

    python run_login.py                # 프로필 전부 (하나씩, VPN 바꿔 가며)
    python run_login.py prof-01        # 그 프로필만
    python run_login.py prof-01 --shot # 성공해도 화면을 shots/ 에 남긴다
    python run_login.py prof-01 --no-keep  # 안 멈추고 줄줄이 돌린다
"""
from __future__ import annotations

import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory

# 윈도우 콘솔은 cp949 다. 출력을 파일로 넘기면 한글·기호에서 터지므로 미리 막아 둔다
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import os
import shutil
import stat
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error as PlaywrightError

import human
from blog_write import _open_link, go_write, is_published, publish, write_post
from browser import keep_alive, launch, measure_ip, save_shot

from config import BASE_DIR, PROFILE_ROOT, Account, Profile, Settings
from testdata import BLOCKS, TITLE, test_images
from naver_login import FAILED, NEED_HUMAN, OK, ensure_login, will_last
from vpn import VpnError, switch_vpn
from zzikko import Zzikko, ZzikkoError

# 아이디 사이에 쉬는 시간. 같은 IP 에서 쉼 없이 셋을 연달아 로그인하지 않는다
PAUSE_RANGE = (8, 20)

# 글을 올린 뒤 둘러보는 뉴스 기사 수와, 하나에 머무는 시간(초)
NEWS_COUNT = 3
NEWS_SECONDS = 30

# ── 바깥에서 갈아끼우는 고리 ──────────────────────────────
# 터미널에서는 그대로 print/input 이고, GUI(`gui.py`)는 자기 것으로 바꿔 끼운다.
# 작업 코드가 화면을 모르게 두려고 이렇게 했다.
#: 돌린 기록이 쌓이는 곳. **무엇이 막혔는지 나중에 같이 보려고** 남긴다
LOG_DIR = BASE_DIR / "logs"
_log_file = None


def _open_log():
    """이번 실행의 기록 파일을 연다. 못 열어도 작업은 그대로 돈다."""
    global _log_file
    if _log_file is not None:
        return _log_file
    try:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        _log_file = open(LOG_DIR / f"{time.strftime('%m%d-%H%M%S')}.log", "w", encoding="utf-8")
    except Exception:
        _log_file = False
    return _log_file


def record(line: str = "") -> None:
    """**파일에만** 적는다.

    ⚠️ `say` 와 따로 둔 이유: 화면(`gui.py`)이 `say` 를 자기 것으로 바꿔 끼우는데,
    그러면 파일에 아무것도 안 남는다. 실제로 그래서 사장님이 돌린 기록이 통째로
    비어 있었다. 화면 쪽도 이걸 같이 부른다.

    기록을 못 남겨도 **작업은 멈추지 않는다.** 로그는 돕는 것이지 일이 아니다.
    """
    handle = _open_log()
    if handle:
        try:
            handle.write(f"{time.strftime('%H:%M:%S')} {line}" + chr(10))
            handle.flush()
        except Exception:
            pass


def _say(line: str = "") -> None:
    """화면에 보여 주고, 파일에도 남긴다."""
    print(line)
    record(line)


say = _say
ask = input
#: 중지 버튼용. GUI 가 넣어 주면 틈틈이 들여다본다
stop_flag: "threading.Event | None" = None


def stopped() -> bool:
    """중지를 눌렀는지. 긴 작업 사이사이에서 본다."""
    return stop_flag is not None and stop_flag.is_set()


def nap(seconds: float) -> None:
    """쉬되, 중지를 누르면 곧바로 깬다."""
    if stop_flag is None:
        time.sleep(seconds)
        return
    stop_flag.wait(seconds)


def current_ip(profile: Profile, settings: Settings) -> str | None:
    """지금 밖에서 보이는 IP. 프로필의 프록시 설정을 그대로 태워서 잰다."""
    probe = Account(id=0, login_id="_ip")
    say("  IP 를 재는 중... (크롬을 잠깐 띄웁니다. 창은 안 보입니다)")
    try:
        with launch(profile, probe, headless=True) as context:
            return measure_ip(context)
    except Exception as error:
        say(f"  IP 를 재지 못했습니다. {type(error).__name__}: {error}")
        return None


def hold(label: str, prompt: str | None = None) -> None:
    """작업을 멈추고 **창을 띄워** 기다린다.

    로그인이 끝난 화면을 눈으로 보라고 두는 자리다. 터미널에서는 `pyautogui.alert`,
    화면(`gui.py`)에서는 그쪽 창이 뜬다 — 어느 쪽이든 확인을 눌러야 다음으로 간다.

    ⚠️ Ctrl+C 로 기다리게 하지 않는다. GUI 에는 Ctrl+C 가 없고, 터미널에서도
    "멈춘 건지 기다리는 건지" 구분이 안 됐다.
    """
    say("     ---------------------------------------------------")
    say(f"     {label} 창을 열어 둡니다. 눈으로 확인하세요.")
    say(f"     {prompt or '확인을 누르면 창을 닫고 다음으로 갑니다.'}")
    say("     ---------------------------------------------------")

    if stop_flag is not None:
        # 화면에서 돌 때는 GUI 가 끼워 준 물음 창이 뜬다
        ask(prompt or f"{label} 창을 다 보셨으면 확인을 누르세요")
    else:
        try:
            import pyautogui

            pyautogui.alert(
                text=prompt or f"{label} 로그인 화면을 확인하세요.\n확인을 누르면 창을 닫습니다.",
                title="블로그 작업기",
            )
        except Exception:
            # 창을 못 띄우면 터미널로 묻는다
            ask(f"     {prompt or '확인을 마쳤으면 Enter'}: ")
    if prompt is None:
        say("     창을 닫습니다")


def _is_news_article(page) -> bool:
    url = urlsplit(page.url)
    return url.hostname == "n.news.naver.com" and (
        url.path.startswith("/article/") or url.path.startswith("/mnews/article/")
    )


NEWS_LINKS = (
    'a[href^="https://n.news.naver.com/mnews/article/"]:visible, '
    'a[href^="https://n.news.naver.com/article/"]:visible'
)


def _article_id(url: str) -> str:
    """기사를 가리키는 `언론사/기사번호`. 같은 기사가 주소 두 가지로 걸려 있어서 이걸로 견준다."""
    return "/".join(urlsplit(url).path.rstrip("/").split("/")[-2:])


def _read_article(page, seconds: float) -> None:
    """기사를 조금씩 내려 가며 그 시간만큼 본다. 중지를 누르면 바로 멈춘다."""
    end = time.monotonic() + seconds
    while not stopped():
        left = end - time.monotonic()
        if left <= 0:
            return
        nap(min(left, random.uniform(1.2, 3.0)))
        if not stopped() and time.monotonic() < end:
            page.mouse.wheel(0, random.randint(180, 420))


def _read_news(context, page) -> None:
    """뉴스 첫 화면에서 **서로 다른** 기사를 하나씩 눌러 읽는다."""
    tried: set[str] = set()
    read = 0
    # 하나쯤 안 열려도 다음 기사로 넘어간다
    for _ in range(NEWS_COUNT + 2):
        if read == NEWS_COUNT or stopped():
            break
        page.bring_to_front()
        if urlsplit(page.url).hostname != "news.naver.com":
            page.goto("https://news.naver.com/", wait_until="domcontentloaded", timeout=15000)
        links = page.locator(NEWS_LINKS)
        links.first.wait_for(state="visible", timeout=8000)
        hrefs = links.evaluate_all("items => items.map(item => item.href)")
        href = next((h for h in hrefs if _article_id(h) not in tried), None)
        if href is None:
            break
        wanted = _article_id(href)
        tried.add(wanted)

        article = _open_link(
            context, page, page.locator(f'a[href="{href}"]:visible').first, "뉴스 기사",
            lambda p: _is_news_article(p) and _article_id(p.url) == wanted, say,
        )
        if article is None or not _is_news_article(article):
            say("     기사가 열리지 않아 다음 기사로 넘어갑니다")
            continue
        read += 1
        article.bring_to_front()
        say(f"     뉴스 기사 {read}/{NEWS_COUNT} 를 {NEWS_SECONDS}초 동안 내려 가며 봅니다")
        _read_article(article, NEWS_SECONDS)
        if article is not page:
            article.close()

    if not read and not stopped():
        raise RuntimeError("네이버 뉴스 기사 페이지를 확인하지 못했습니다")


def _open_news_and_mail(context) -> None:
    if stopped():
        return

    page = context.new_page()
    say("     네이버 메인으로 이동합니다")
    page.goto("https://www.naver.com/", wait_until="domcontentloaded", timeout=15000)
    nap(2)
    if stopped():
        return

    say("     네이버 뉴스로 이동합니다")
    page.goto("https://news.naver.com/", wait_until="domcontentloaded", timeout=15000)
    _read_news(context, page)
    if stopped():
        return

    say("     네이버 메일로 이동합니다")
    page.bring_to_front()
    page.goto("https://mail.naver.com/", wait_until="domcontentloaded", timeout=15000)
    nap(2)
    say("     브라우저를 닫습니다")


def popup(message: str, title: str = "블로그 작업기") -> None:
    """**창 하나 띄우고** 확인을 누를 때까지 기다린다.

    터미널에서는 `pyautogui.alert`, 화면(`gui.py`)에서는 그쪽 창이 뜬다
    (그쪽 창이어야 '중지' 로도 빠져나온다).
    """
    if stop_flag is not None:
        ask(message)
        return
    try:
        import pyautogui

        pyautogui.alert(text=message, title=title)
    except Exception:
        ask(f"{message}\n확인을 마쳤으면 Enter: ")


def finish_alert(message: str) -> None:
    """다 끝났다고 알린다. 검은 창이 그냥 닫혀 버리면 결과를 볼 틈이 없다."""
    popup(message, "블로그 작업기 — 끝")


def _draft_cards(cards: dict, folder: Path, skin: int = 0) -> dict[str, Path]:
    """원고에 딸린 시세표를 그림으로 만든다.

    `skin` 은 이 블로그가 쓰는 양식 번호다. 블로그마다 달라야 **열다섯 개가 다
    똑같아 보이지 않는다** (`skins.py` 참고).
    """
    from cards import Deck, esc

    images = {}
    with Deck(skin=skin, out_dir=folder, log=say) as deck:
        for key, card in cards.items():
            rows = [[esc(value) for value in row] for row in card["rows"]]
            image = deck.table("", card["title"], card["columns"], rows, foot=card["source"])
            if image is None:
                raise RuntimeError(f"원고의 시세표 이미지를 만들지 못했습니다 ({card['title']})")
            images[key] = image
    return images


#: 발행을 누르기 시작한 원고들. 메일까지 보기 전에 프로그램이 꺼지면 찍고에는 '작성 대기' 로
#: 남는다. 그걸 다시 집으면 **같은 글이 또 공개되므로**, 여기 적힌 것은 쓰지 않고 사람에게 돌린다
PUBLISHED_FILE = LOG_DIR / "published-drafts.txt"


def _published_keys() -> list[str]:
    try:
        return PUBLISHED_FILE.read_text(encoding="utf-8").split("\n")
    except FileNotFoundError:
        return []


def _mark_published(api: Zzikko, draft: dict, on: bool) -> None:
    key = f"{api.base} {draft['id']}"
    keys = [k for k in _published_keys() if k and k != key] + ([key] if on else [])
    PUBLISHED_FILE.parent.mkdir(parents=True, exist_ok=True)
    PUBLISHED_FILE.write_text("\n".join(keys), encoding="utf-8")


def _set_aside(api: Zzikko, draft: dict) -> None:
    """이미 발행한 원고를 '승인 대기' 로 돌린다. 지워지지 않고, 저절로 또 올라가지도 않는다."""
    api.unapprove_draft(draft)
    _mark_published(api, draft, False)
    say(f"     원고 #{draft['id']} 는 이미 발행했으므로 '승인 대기' 로 돌렸습니다")
    say("     다시 쓰려면 어드민에서 '작성 대기' 로 바꿔 주세요 (블로그에 올라간 글은 그대로입니다)")


def _complete_draft(api: Zzikko, profile: Profile, draft: dict) -> None:
    """메일까지 다 본 원고를 '편집기 입력 완료' 로 바꾼다.

    작업하는 동안 '작성 대기' 로 돌려 두었으므로, 다시 집어서 그 표로 완료를 알린다.
    한참 쉰 뒤라 연결이 끊겼을 수 있어 몇 번 해 본다.
    """
    for attempt in (1, 2, 3):
        try:
            again = api.claim_draft(profile)
            if again is None or again["id"] != draft["id"]:
                # 작업하는 사이 사람이 승인을 거뒀거나 지웠다. 남의 원고를 집었으면 돌려놓는다
                if again is not None:
                    api.finish_draft(again, False)
                break
            api.finish_draft(again, True)
            _mark_published(api, draft, False)
            say(f"     원고 #{draft['id']} 를 '편집기 입력 완료' 로 바꿨습니다")
            return
        except Exception as error:
            say(f"     원고 완료를 알리지 못했습니다 ({attempt}/3) {type(error).__name__}: {error}")
            api.session.close()
            time.sleep(2)
    say(f"     !! 원고 #{draft['id']} 를 완료로 바꾸지 못했습니다. 어드민에서 상태를 확인해 주세요")
    human.call_human()


def _write_queued_draft(api: Zzikko, profile: Profile, editor, frame) -> dict | None:
    """원고 하나를 편집기에 적는다. 다 적었으면 그 원고를 돌려준다.

    ⚠️ 집자마자 **'작성 대기' 로 돌려 둔다.** 뉴스와 메일까지 본 뒤에야 `_complete_draft` 가 완료로
    바꾼다. 도중에 꺼지거나 중지해도 원고가 '입력 중' 에 갇히지 않고 그대로 남는다.
    """
    draft = api.claim_draft(profile)
    if draft is None:
        say("     작성 대기 원고가 없습니다. 편집기를 열어 둡니다.")
        return None
    api.finish_draft(draft, False)
    if f"{api.base} {draft['id']}" in _published_keys():
        say(f"     !! 원고 #{draft['id']} 는 지난번에 발행을 누른 뒤 프로그램이 꺼졌습니다. 또 쓰지 않습니다")
        _set_aside(api, draft)
        return None

    done = False
    missed: list[str] = []
    say(f"     찍고 원고 #{draft['id']} 입력을 시작합니다")
    try:
        with TemporaryDirectory(prefix="zzikko-blog-") as folder:
            sections = [{"text": draft["intro"], "card": draft["card"]}]
            sections.extend(draft.get("morePrices", []))
            if draft.get("comparison"):
                sections.append({"text": draft.get("middle", ""), "card": draft["comparison"]})
            elif draft.get("middle"):
                sections.append({"text": draft["middle"]})
            sections.extend(draft.get("details", []))
            sections.append({"text": draft["outro"]})
            # 글 맨 앞 제목 이미지. 못 받으면 여기서 멈춘다 — 빠진 채로 발행하지 않는다
            cover = Path(folder) / f"{time.strftime('%m%d-%H%M%S')}-s{profile.skin}-00-제목.png"
            cover.write_bytes(api.draft_cover(draft))
            cards = {}
            blocks = [("image", "cover")]
            for index, section in enumerate(sections):
                blocks.extend(("text", line) for line in section["text"].splitlines() if line.strip())
                if "card" in section:
                    key = f"card-{index}"
                    cards[key] = section["card"]
                    blocks.append(("image", key))
            if draft.get("links"):
                blocks.append(("blank", ""))  # 본문과 링크 사이는 한 줄 띄운다
                blocks.append(("text", "출처 및 참고 링크"))
                for link in draft["links"]:
                    # 텍스트가 비면 주소를 그대로 적고, 있으면 그 글자에 링크를 건다
                    blocks.append(("link", (link.get("title", ""), link["url"])))
            # 카드용 Playwright는 편집기와 별도 스레드에서 실행한다.
            with ThreadPoolExecutor(max_workers=1) as executor:
                images = executor.submit(_draft_cards, cards, Path(folder), profile.skin).result()
            images["cover"] = cover
            done = write_post(editor, frame, draft["title"], blocks, images, log=say, missed=missed)
    finally:
        if not done:
            say("     원고 입력을 마치지 못했습니다. '작성 대기' 로 그대로 둡니다")
            human.call_human()
    return {**draft, "missed": missed} if done else None


def _publish_draft(context, api: Zzikko, account: Account, draft: dict, editor, frame) -> bool:
    """발행까지 누른다. 스스로 확인하지 못하면 사람에게 맡긴다. 올라갔으면 True."""
    # ⚠️ 누르기 **전에** 적는다. 누른 뒤에 적으면 그 사이 꺼졌을 때 모른다
    _mark_published(api, draft, True)
    if draft["missed"]:
        say(f"     !! 링크를 못 건 글이라 발행하지 않았습니다: {', '.join(draft['missed'])}")
        prompt = "링크가 빠진 곳이 있어 발행하지 않았어요. 링크를 걸고 직접 발행한 뒤 확인을 누르세요."
        pressed = False
    else:
        done = publish(editor, frame, log=say, stopped=stopped)
        if done:
            return True
        pressed = done is None
        prompt = "발행됐는지 확인하지 못했어요. 블로그를 보고, 안 올라갔으면 직접 발행한 뒤 확인을 누르세요."
    if not stopped():
        human.call_human()
        keep_alive(context, lambda: hold(account.login_id, prompt))
    # 중지했어도 이미 눌렀으면 올라간 것으로 친다. 모를 때는 또 쓰지 않는 쪽이 낫다
    return not stopped() or pressed or is_published(editor)


def run_account(
    profile: Profile,
    account: Account,
    settings: Settings,
    api: Zzikko,
    shot: bool = False,
    keep: bool = True,
    test_write: bool = False,
    login_only: bool = False,
) -> str:
    say(f"  {account.login_id}: 크롬 창을 엽니다...")
    with launch(profile, account, headless=settings.headless) as context:
        # 작업 직전에 한 번 더 확인한다 — 도중에 VPN 이 끊기면 사무실 IP 로 글을 쓰게 된다
        seen = measure_ip(context)
        if profile.expected_ip and seen != profile.expected_ip:
            say(f"  {account.login_id}: IP 가 {seen} 로 바뀌었습니다. 건너뜁니다")
            return NEED_HUMAN

        # 로그인은 사람이 한다. 안 돼 있으면 창을 띄우고 기다린다
        def wait_for_login(message: str) -> None:
            # 기다리는 동안 어드민에도 '필요' 로 보이게 먼저 알린다. 못 알려도 로그인은 받는다
            try:
                api.need_login(profile)
            except Exception as error:
                say(f"     로그인 상태를 적지 못했습니다. {type(error).__name__}: {error}")
            keep_alive(context, lambda: popup(message))

        result = ensure_login(
            context, account, alert=wait_for_login, stopped=lambda: stopped() or settings.headless, log=say
        )

        if result != OK and settings.headless:
            say("     headless 로는 직접 로그인할 수 없습니다. settings.json 에서 headless 를 꺼 주세요")
        if login_only and result == OK and not will_last(context):
            # 지금은 들어가 있어도 크롬을 닫으면 풀린다. '완료' 로 적으면 안 된다
            say("     !! '로그인 상태 유지' 를 켜지 않아 크롬을 닫으면 풀립니다. 다시 '로그인' 을 눌러 주세요")
            api.need_login(profile)
            return NEED_HUMAN

        if shot or (result != OK and not login_only):
            path = save_shot(context, f"{account.login_id}-{result}")
            if path:
                say(f"     화면을 남겼습니다: {path}")

        if result == OK:
            try:
                api.report_login(account, ok=True, profile=profile.name)
            except ZzikkoError as error:
                say(f"     보고 실패: {error}")

        if login_only:
            return result

        # 로그인이 됐으면 블로그 탭을 거쳐 글쓰기까지 들어가 둔다.
        # 시험 글 또는 찍고에서 검수된 원고를 편집기에 입력한다
        wrote_draft = None
        if result == OK:
            say(f"  {account.login_id}: 블로그 → 글쓰기로 들어갑니다")
            page = context.pages[0] if context.pages else None
            opened = go_write(context, page, log=say) if page is not None else None
            if opened is None:
                say(f"  {account.login_id}: 글쓰기 화면까지 가지 못했습니다")
                path = save_shot(context, f"{account.login_id}-write-fail")
                if path:
                    say(f"     화면을 남겼습니다: {path}")
                human.call_human()
            else:
                say(f"  {account.login_id}: 글쓰기 준비 완료 (제목 칸)")
                if test_write:
                    editor, frame = opened
                    done = write_post(editor, frame, TITLE, BLOCKS, test_images(), log=say)
                    if not done:
                        say(f"  {account.login_id}: 시험 글을 다 적지 못했습니다")
                        human.call_human()
                else:
                    editor, frame = opened
                    try:
                        wrote_draft = _write_queued_draft(api, profile, editor, frame)
                    except (ZzikkoError, RuntimeError, OSError) as error:
                        say(f"     찍고 원고 처리 실패: {error}")
                if shot or test_write:
                    path = save_shot(context, f"{account.login_id}-write")
                    if path:
                        say(f"     화면을 남겼습니다: {path}")

        if wrote_draft:
            finished = published = False
            try:
                if not settings.headless and not stopped():
                    editor.bring_to_front()
                    published = True  # 누르다 넘어지면 올라갔는지 모른다. 또 쓰지 않는 쪽을 고른다
                    published = _publish_draft(context, api, account, wrote_draft, editor, frame)
                    if published:
                        _open_news_and_mail(context)
                        finished = not stopped()
            except (PlaywrightError, RuntimeError) as error:
                say(f"     작성 후 이동을 마치지 못했습니다: {error}")
            finally:
                if finished:
                    _complete_draft(api, profile, wrote_draft)
                elif published:
                    say("     발행은 했지만 메일까지 마치지 못했습니다")
                    try:
                        _set_aside(api, wrote_draft)
                    except Exception as error:
                        # 적어 둔 번호가 남아 있어서 다음에 집어도 또 쓰지 않는다
                        say(f"     !! {type(error).__name__}: {error}")
                else:
                    _mark_published(api, wrote_draft, False)
                    say(f"     발행하지 않아 원고 #{wrote_draft['id']} 를 '작성 대기' 로 둡니다")
        elif keep:
            keep_alive(context, lambda: hold(account.login_id))
        return result


def run_profile(
    profile: Profile,
    settings: Settings,
    api: Zzikko,
    tally: dict[str, int],
    shot: bool = False,
    keep: bool = True,
    test_write: bool = False,
    login_only: bool = False,
) -> None:
    say("")
    say(f"[{profile.name}] 아이디 {len(profile.accounts)}개")
    if not profile.accounts:
        # 찍고가 쓸 수 있는 계정만 내려주므로, 여기서는 두 경우를 구분할 수 없다
        say("  돌릴 아이디가 없습니다")
        say("     - 네이버 계정 화면에서 블로그 프로필 칸에 이 이름을 적었는지")
        say("     - 그 아이디가 '사용 불가' 로 꺼져 있지는 않은지")
        return
    if len(profile.accounts) > 1:
        # 프로필 하나에 아이디 하나가 원칙이다. 어긋났으면 알리고 그대로 돈다
        say("  !! 아이디가 여러 개 붙어 있습니다. 어드민에서 하나만 남겨주세요")

    # ── VPN 을 이 프로필 자리로 옮긴다 (자동이면 명령으로, 아니면 사람에게 부탁)
    try:
        switch_vpn(profile, settings, log=say, stopped=stopped)
    except VpnError as error:
        say(f"  !! {error}. 이 프로필은 건너뜁니다 (네이버에 로그인하지 않습니다)")
        return
    # IP 가 바뀌면 찍고와 맺어 둔 연결은 죽은 것이다. 버리고 새로 맺게 한다 (로그인은 남는다)
    api.session.close()
    if stopped():
        say("  중지했습니다")
        return

    seen = current_ip(profile, settings)
    if seen is None:
        return

    if not profile.expected_ip:
        # 처음이면 지금 IP 를 그 프로필의 것으로 적어 둔다 (손으로 적다 오타 나는 걸 막는다)
        say(f"  지금 IP {seen} 를 이 프로필의 IP 로 기록합니다")
        try:
            api.record_ip(profile, seen)
        except ZzikkoError as error:
            say(f"  기록 실패: {error}")
        profile.expected_ip = seen
    elif seen != profile.expected_ip:
        say(f"  !! IP 가 맞지 않습니다, 지금 {seen} / 이 프로필은 {profile.expected_ip}")
        say("     VPN 을 이 프로필 자리로 바꾸고 다시 돌려주세요. 로그인하지 않습니다.")
        return
    else:
        say(f"  IP 확인 {seen}")

    for index, account in enumerate(profile.accounts):
        if index:
            pause = random.uniform(*PAUSE_RANGE)
            say(f"  {pause:.0f}초 쉬는 중...")
            nap(pause)
        if stopped():
            say("  중지했습니다")
            return
        try:
            result = run_account(profile, account, settings, api, shot, keep, test_write, login_only)
        except Exception as error:  # 한 계정이 넘어져도 나머지는 돌린다
            say(f"  {account.login_id}: 열지 못했습니다. {type(error).__name__}: {error}")
            result = FAILED
        tally[result] = tally.get(result, 0) + 1


def _unlock(func, path, _error=None) -> None:
    """읽기 전용 파일이 걸리면 표시를 떼고 다시 지운다 (윈도우에서 흔하다)."""
    try:
        os.chmod(path, stat.S_IWRITE)
    except OSError:
        pass
    func(path)


def remove_folder(folder: "Path", name: str) -> bool:
    """크롬 프로필 폴더를 지운다.

    ⚠️ 크롬이 막 닫혔으면 폴더가 잠깐 잠겨 있다. 한 번 실패했다고 포기하지 않고
    쉬었다 몇 번 더 해 본다 — 여기서 포기하면 로그인된 쿠키가 PC 에 남는다.
    """
    if not folder.exists():
        say(f"  {name}: 폴더가 없습니다 (이 PC 에서 안 돌린 프로필)")
        return True
    for attempt in (1, 2, 3):
        try:
            shutil.rmtree(folder, onexc=_unlock)
            say(f"  {name}: 폴더 지움 ({folder})")
            return True
        except Exception as error:
            say(f"  {name}: 폴더가 잠겨 있습니다 ({attempt}/3) {type(error).__name__}")
            nap(2.0)
    say(f"  {name}: 폴더를 지우지 못했습니다 — 크롬 창을 모두 닫고 다시 돌려주세요")
    say("     목록에는 그대로 둡니다 (다음 번에 다시 지웁니다)")
    return False


def clean_pending(api: Zzikko) -> int:
    """찍고에서 '삭제 대기' 로 돌려 둔 프로필을 치운다. 치운 개수를 돌려준다.

    **폴더를 먼저 지우고 행을 지운다.** 순서가 바뀌면 표시가 사라져서 폴더가 영영 남는다
    (그 안에 로그인된 쿠키가 들어 있다). 폴더를 못 지우면 행도 두고 다음 번에 다시 시도한다.

    ⚠️ **아무것도 없을 때도 말한다.** 조용히 지나가면 "삭제가 안 된다" 와
    "지울 게 없다" 가 구분되지 않는다.
    """
    try:
        pending = api.pending_delete()
    except ZzikkoError as error:
        say(f"치울 목록을 받지 못했습니다: {error}")
        return 0
    if not pending:
        say("지울 프로필 없음 (어드민에서 상태를 '삭제 대기' 로 바꿔 두면 여기서 지웁니다)")
        return 0

    say(f"'삭제 대기' 프로필 {len(pending)}개를 치웁니다: {', '.join(n for _, n in pending)}")
    done = 0
    for profile_id, name in pending:
        if not remove_folder(PROFILE_ROOT / name, name):
            continue
        try:
            api.delete_profile(profile_id)
            say(f"  {name}: 찍고 목록에서도 지움")
            done += 1
        except ZzikkoError as error:
            say(f"  {name}: 찍고 목록에서 지우지 못했습니다. {error}")
    return done


def _say_bona_mode() -> None:
    """보나IP 를 자동으로 바꿀 수 있는 상태인지 한 줄로 알린다.

    ⚠️ 목록 읽기·누르기가 **관리자 권한일 때만** 된다. 권한이 없으면 목록이
    오류가 아니라 **0줄로** 읽혀서, 모르면 "IP 가 없다" 로 헷갈린다.
    """
    try:
        import bona
    except Exception:
        return
    if not bona.is_running():
        return
    if bona.is_admin():
        if bona.find_window() is None:
            say("  보나IP: 자동 전환 켬 (작업할 때 로그인하고 끝나면 로그아웃합니다)")
        else:
            say(f"  보나IP: 자동 전환 켬 (줄 {len(bona.list_ips())}개)")
    else:
        say("  보나IP: 자동 전환 끔 — 관리자 권한으로 띄우면 로그인·IP 변경·로그아웃을 알아서 합니다")
        say("     (지금은 바꿀 때가 되면 알려드리고, 바뀌면 이어갑니다)")


def _bona_watching() -> bool:
    """보나IP 가 떠 있나. 떠 있으면 **Enter 를 묻지 않는다** —
    다음 프로필을 시작할 때 `switch_vpn` 이 알아서 지켜보기 때문이다."""
    try:
        import bona

        return bona.is_running()
    except Exception:
        return False


def _leave_bona(settings: Settings) -> None:
    """작업이 끝나면 보나IP 에서 나온다. 중간에 멈추거나 넘어져도 부른다."""
    if settings.vpn_command:
        return  # 다른 VPN 을 쓰는 중이다
    try:
        import bona

        bona.logout(say)
    except Exception as error:
        say(f"  보나IP 로그아웃을 하지 못했습니다. {type(error).__name__}: {error}")


def clean_only() -> int:
    """지우는 것만 한다 — 프로그램을 켤 때와 '삭제 처리' 버튼이 부른다."""
    try:
        settings = Settings.load()
        api = Zzikko(settings)
        api.login()
    except (FileNotFoundError, ValueError, ZzikkoError) as error:
        say(f"찍고에 붙지 못해 삭제를 건너뜁니다: {error}")
        return 0
    return clean_pending(api)


def run(
    only: str | None = None,
    shot: bool = False,
    keep: bool = True,
    test_write: bool = False,
    names: set[str] | None = None,
    login_only: bool = False,
) -> int:
    """실제로 도는 몸통. 터미널(`main`)과 자동 작업(`watch.py`)이 같이 쓴다.

    `names` 를 주면 그 프로필들만 돈다 — 원고가 없는 계정으로 로그인하지 않게.
    `login_only` 면 글은 안 쓰고, 어드민에서 로그인 상태가 '필요' 인 프로필만 차례로 로그인시킨다.
    """

    try:
        settings = Settings.load()
    except (FileNotFoundError, ValueError) as error:
        say(error)
        return 1

    if login_only:
        say("로그인 상태가 '필요' 인 프로필을 차례로 엽니다")
    else:
        say(
            f"돌립니다 — 프로필 {only or ', '.join(sorted(names or ())) or '(전부)'}"
            f" / 시험 글 쓰기 {'켬' if test_write else '끔'}"
            f" / 창 열어두기 {'켬' if keep else '끔'}"
            f" / 화면 남기기 {'켬' if shot else '끔'}"
        )
    if not test_write and not login_only:
        say("  찍고에서 선택한 프로필의 작성 대기 원고를 가져옵니다")
    _say_bona_mode()

    api = Zzikko(settings)
    try:
        api.login()
    except ZzikkoError as error:
        say(error)
        return 1

    # 돌리기 전에 치운다 — 지울 프로필로 로그인하는 일이 없게
    clean_pending(api)

    try:
        profiles = api.profiles(only)
    except ZzikkoError as error:
        say(error)
        return 1

    if names is not None:
        profiles = [p for p in profiles if p.name in names]
    if login_only:
        if any(p.logged_in is None for p in profiles):
            say("찍고가 아직 로그인 상태를 알려 주지 않습니다. 웹을 먼저 배포해 주세요.")
            return 1
        profiles = [p for p in profiles if p.accounts and not p.logged_in]
        if not profiles:
            say("로그인이 필요한 프로필이 없습니다.")
            return 0
        say(f"  {len(profiles)}개: {', '.join(p.name for p in profiles)}")
    if not profiles:
        say("돌릴 프로필이 없습니다. 찍고 어드민 > 블로그 프로필에서 추가해 주세요.")
        return 1

    if (keep or login_only) and settings.headless:
        # 창이 안 뜨는데 붙잡아 봐야 볼 것이 없다
        say("settings.json 의 headless 가 true 라 창이 뜨지 않습니다. false 로 바꿔 주세요.")
        return 1

    tally = {OK: 0, FAILED: 0, NEED_HUMAN: 0}
    try:
        for index, profile in enumerate(profiles):
            if stopped():
                say("중지했습니다")
                break
            run_profile(profile, settings, api, tally, shot, keep, test_write, login_only)
            if index < len(profiles) - 1 and not settings.vpn_command and not _bona_watching():
                nxt = profiles[index + 1]
                # 다음 프로필이 **같은 IP** 면 VPN 을 그대로 둬도 된다 (목록이 IP 순으로 온다)
                if nxt.expected_ip and nxt.expected_ip == profile.expected_ip:
                    say(f"  다음 [{nxt.name}] 도 같은 IP 입니다. VPN 그대로 이어갑니다")
                    continue
                where = f" ({nxt.vpn_location})" if nxt.vpn_location else ""
                say("")
                answer = ask(f"다음은 [{nxt.name}]{where} 입니다. VPN 을 바꾸고 Enter (그만두려면 q): ")
                if answer.strip().lower() == "q":
                    break
    finally:
        # 크롬은 이미 다 닫혔다. 열린 채로 IP 를 풀면 네이버가 원래 IP 를 보게 된다
        _leave_bona(settings)

    if _log_file:
        say(f"기록: {_log_file.name}")
    summary = f"끝났습니다. 성공 {tally[OK]} · 실패 {tally[FAILED]} · 사람 확인 필요 {tally[NEED_HUMAN]}"
    if login_only:
        # IP 가 안 맞아 열지도 못한 것까지 '남음' 으로 센다
        summary = f"로그인 끝. 완료 {tally[OK]} · 아직 필요 {len(profiles) - tally[OK]}"
    say("")
    say(summary)
    if (keep or login_only) and not stopped():
        # 이것저것 다 끝났으면 창 하나 띄우고 멈춘다 (눈으로 보라고)
        finish_alert(summary)
    return 0


def main() -> int:
    """터미널에서 들어오는 자리. 옵션만 읽어 `run` 에 넘긴다."""
    options = {"--shot", "--keep", "--no-keep", "--test-write"}
    args = [a for a in sys.argv[1:] if a not in options]
    return run(
        only=args[0] if args else None,
        # --shot 을 붙이면 성공했을 때도 화면을 남긴다 (문제를 같이 들여다볼 때)
        shot="--shot" in sys.argv,
        # 로그인이 끝나면 창을 띄워 기다린다. 줄줄이 돌리고 싶으면 --no-keep
        keep="--no-keep" not in sys.argv,
        # --test-write 를 붙이면 글쓰기까지 간 뒤 시험 글을 적는다 (완료는 안 누른다)
        test_write="--test-write" in sys.argv,
    )


def check_ip(profile_name: str) -> None:
    """프록시·VPN 이 제대로 물렸는지만 본다.

    python -c "import run_login; run_login.check_ip('prof-01')"
    """
    settings = Settings.load()
    api = Zzikko(settings)
    api.login()
    profiles = api.profiles(profile_name)
    if not profiles:
        say(f"프로필 {profile_name} 을 찾지 못했습니다")
        return
    profile = profiles[0]
    seen = current_ip(profile, settings)
    expected = profile.expected_ip or "(아직 없음)"
    mark = "" if not profile.expected_ip else (" 맞음" if seen == profile.expected_ip else " 다름!")
    say(f"{profile.name}: 지금 {seen} / 기대 {expected}{mark}")


if __name__ == "__main__":
    raise SystemExit(main())

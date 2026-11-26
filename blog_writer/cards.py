"""데이터로 블로그 이미지를 만든다 — **HTML 을 그려서 사진으로 찍는다.**

matplotlib 같은 걸 새로 깔지 않는다. 작업기가 이미 크로미움을 들고 있으니
HTML/CSS 로 그린 뒤 그 부분만 찍으면 된다. 윈도우 한글 글꼴을 그대로 쓰고,
2배 해상도로 찍어서 네이버에서도 선명하다.

왜 이렇게 하나:
  - **저작권이 100% 내 것이다.** 남의 사진을 긁어 쓰면 몇 년 뒤 합의금 요구가 온다
  - **유니크하다.** 스톡 사진은 남들도 쓰고, 네이버는 중복 이미지를 본다
  - **데이터만 갈아끼우면 무한히 나온다.** 지역 × 주 단위로 글감이 자동으로 생긴다

쓰는 법:

    from cards import Deck

    with Deck() as deck:
        a = deck.stat("찍고 · 지역 시세", "수원 휴대폰 시세", "11월 26일 기준",
                      [("실린 기종", "6종", "SK · KT · LG"), ...], foot="자료: …")
        b = deck.table("수원 · 11월 26일", "기종별 최저가",
                       ["기종", "가입유형", "할부원금"], rows, foot="자료: …")

    blocks = [("text", "…"), ("image", "a"), ("text", "…")]
    write_post(page, frame, title, blocks, {"a": a, "b": b})

⚠️ **브라우저를 하나만 띄워 돌려 쓴다.** 이미지마다 새로 띄우면 장당 2~3초씩 샌다.
   그래서 `Deck` 이 `with` 블록이다 — 안에서 필요한 걸 다 만들고 나온다.
"""
from __future__ import annotations

import time
import urllib.parse
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
# 만든 그림이 쌓이는 곳 (git 에 올리지 않는다)
CARD_DIR = BASE_DIR / "cards_out"

# 글자가 들어갈 너비. 네이버 블로그 본문이 약 966px 이라 그보다 조금 좁게 잡고
# 2배로 찍는다 (실제 파일은 1800px). 더 키워도 네이버가 줄여서 득이 없다
CARD_WIDTH = 900

# 통신사 색. 배지로 쓴다
CARRIER_COLOR = {
    "SK": "#e11d48",
    "SKT": "#e11d48",
    "KT": "#0f172a",
    "LG": "#db2777",
    "LGU+": "#db2777",
    "U+": "#db2777",
}

CSS = """
* { margin:0; padding:0; box-sizing:border-box; }
body { font-family:'Pretendard','맑은 고딕','Malgun Gothic','Apple SD Gothic Neo',sans-serif;
       background:#fff; -webkit-font-smoothing:antialiased; }
.card { width:__W__px; padding:44px 48px; }
.eyebrow { font-size:19px; color:__ACCENT__; font-weight:700; letter-spacing:-.02em; }
.title { font-size:40px; font-weight:800; color:#111827; margin-top:10px;
         letter-spacing:-.03em; line-height:1.22; }
.sub { font-size:18px; color:#6b7280; margin-top:10px; }

.stats { display:flex; gap:14px; margin-top:28px; }
.stat { flex:1; min-width:0; background:#f8fafc; border:1px solid #e5e7eb;
        border-radius:14px; padding:20px 22px; }
.stat .k { font-size:15px; color:#6b7280; }
.stat .v { font-size:28px; font-weight:800; color:#111827; margin-top:6px;
           letter-spacing:-.02em; word-break:keep-all; }
.stat .d { font-size:15px; font-weight:700; margin-top:4px; color:#6b7280; }

table { width:100%; border-collapse:collapse; margin-top:16px; }
th, td { padding:15px 12px; text-align:left; font-size:18px; border-bottom:1px solid #eef2f7;
         word-break:keep-all; }
th { font-size:15px; color:#6b7280; font-weight:600; background:#f8fafc; }
td.num, th.num { text-align:right; }
td.num { font-weight:800; font-size:20px; }

.bars { margin-top:30px; display:flex; align-items:flex-end; gap:26px; height:230px; }
.bar { flex:1; min-width:0; display:flex; flex-direction:column; align-items:center;
       justify-content:flex-end; height:100%; }
.bar .amt { font-size:17px; font-weight:800; color:#111827; margin-bottom:8px; }
.bar .fill { width:100%; border-radius:10px 10px 0 0;
             background:linear-gradient(180deg,__ACCENT_SOFT__,__ACCENT__); }
.bar .lb { font-size:16px; color:#6b7280; margin-top:10px; text-align:center; line-height:1.4; }
.bar .lb small { font-size:13px; }

.badge { display:inline-block; color:#fff; font-size:13px; font-weight:700;
         padding:4px 10px; border-radius:7px; margin-right:7px; vertical-align:2px; }
.dim { color:#6b7280; font-size:14px; }
.was { color:#9ca3af; text-decoration:line-through; font-size:17px; font-weight:600; }
.arrow { color:#9ca3af; font-size:17px; padding:0 8px; }
.up { color:#dc2626; } .down { color:#2563eb; } .flat { color:#6b7280; }
.axis { margin-top:14px; font-size:14px; color:#9ca3af; }
.foot { margin-top:16px; font-size:14px; color:#9ca3af; line-height:1.6; }
.empty { margin-top:30px; padding:40px; text-align:center; font-size:20px;
         color:#9ca3af; background:#f8fafc; border-radius:14px; }
"""


def esc(value) -> str:
    """HTML 에 그대로 넣기 전에 막는다.

    ⚠️ 데이터는 사람이 올린 시세표에서 온다. 기종 이름에 `<` 하나만 있어도 판이
    깨지고, 더 나쁘면 엉뚱한 게 끼어든다.
    """
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def badge(carrier: str) -> str:
    """통신사 배지. 모르는 이름이면 회색으로."""
    color = CARRIER_COLOR.get(str(carrier).upper().strip(), "#64748b")
    return f"<span class='badge' style='background:{color}'>{esc(carrier)}</span>"


def money(value, unit: str = "만원", free: str = "0원") -> str:
    """돈. 0 은 눈에 띄게 따로 쓴다 (시세표에서 0원이 제일 중요하다)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return esc(value)
    if number == 0 and free:
        return f"<span class='down'>{esc(free)}</span>"
    text = f"{number:,.0f}" if number == int(number) else f"{number:,.2f}"
    return f"{text}{esc(unit)}"


def delta(value, unit: str = "만원") -> str:
    """증감. 오르면 빨강, 내리면 파랑 (한국에서 쓰는 방향)."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return esc(value)
    if number == 0:
        return f"<span class='flat'>변동 없음</span>"
    css = "up" if number > 0 else "down"
    text = f"{number:+,.0f}" if number == int(number) else f"{number:+,.2f}"
    return f"<span class='{css}'>{text}{esc(unit)}</span>"


def arrow(before, after, unit: str = "만원") -> str:
    """지난번 → 이번. 표에서 한 칸에 넣는다."""
    return (
        f"<span class='was'>{esc(before)}{esc(unit)}</span>"
        f"<span class='arrow'>→</span>{money(after, unit)}"
    )


class Deck:
    """그림 한 묶음. `with` 안에서 필요한 걸 다 만든다.

    ⚠️ 브라우저를 하나만 띄워 돌려 쓴다 — 장마다 새로 띄우면 2~3초씩 샌다.
    """

    def __init__(self, out_dir: Path | None = None, accent: str = "#2563eb",
                 accent_soft: str = "#60a5fa", prefix: str = "", log=print) -> None:
        self.log = log
        self.out_dir = Path(out_dir) if out_dir else CARD_DIR
        self.accent = accent
        self.accent_soft = accent_soft
        self.prefix = prefix or time.strftime("%m%d-%H%M%S")
        self._pw = None
        self._browser = None
        self._page = None
        self._seq = 0

    # ── 열고 닫기 ────────────────────────────────────────
    def __enter__(self) -> "Deck":
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self._pw = sync_playwright().start()
        self._browser = self._pw.chromium.launch()
        self._page = self._browser.new_page(
            viewport={"width": CARD_WIDTH + 100, "height": 1400},
            device_scale_factor=2,  # 네이버에서 흐릿하지 않게
        )
        return self

    def __exit__(self, *_) -> None:
        for close in (
            lambda: self._browser and self._browser.close(),
            lambda: self._pw and self._pw.stop(),
        ):
            try:
                close()
            except Exception:
                pass

    # ── 공통 ─────────────────────────────────────────────
    def _shot(self, body: str, name: str) -> Path:
        # ⚠️ `%` 서식을 쓰면 안 된다 — CSS 안의 `width:100%` 를 서식으로 읽고 터진다
        css = (
            CSS.replace("__W__", str(CARD_WIDTH))
            .replace("__ACCENT_SOFT__", self.accent_soft)
            .replace("__ACCENT__", self.accent)
        )
        html = f"<!doctype html><meta charset='utf-8'><style>{css}</style>{body}"
        self._page.goto("data:text/html;charset=utf-8," + urllib.parse.quote(html))
        self._page.wait_for_timeout(250)  # 글꼴이 자리 잡을 틈
        self._seq += 1
        path = self.out_dir / f"{self.prefix}-{self._seq:02d}-{name}.png"
        self._page.locator(".card").screenshot(path=str(path))
        return path

    def _head(self, eyebrow: str, title: str, sub: str = "") -> str:
        parts = []
        if eyebrow:
            parts.append(f"<div class='eyebrow'>{esc(eyebrow)}</div>")
        parts.append(f"<div class='title'>{esc(title)}</div>")
        if sub:
            parts.append(f"<div class='sub'>{esc(sub)}</div>")
        return "".join(parts)

    @staticmethod
    def _foot(foot: str) -> str:
        return f"<div class='foot'>{foot}</div>" if foot else ""

    # ── 판 종류 ──────────────────────────────────────────
    def stat(self, eyebrow: str, title: str, sub: str = "",
             stats: list | None = None, foot: str = "", name: str = "대표") -> Path:
        """대표 카드 — 제목과 **핵심 숫자 2~4개.** 글 맨 위에 쓴다.

        `stats` 는 `[(이름, 값, 덧말), ...]`. 덧말은 없어도 된다.
        ⚠️ 넷을 넘으면 칸이 좁아 글자가 깨진다. 넘치면 앞의 넷만 쓴다.
        """
        items = list(stats or [])[:4]
        cells = "".join(
            "<div class='stat'>"
            f"<div class='k'>{esc(item[0])}</div>"
            f"<div class='v'>{item[1]}</div>"
            + (f"<div class='d'>{item[2]}</div>" if len(item) > 2 and item[2] else "")
            + "</div>"
            for item in items
        )
        block = f"<div class='stats'>{cells}</div>" if cells else ""
        return self._shot(
            f"<div class='card'>{self._head(eyebrow, title, sub)}{block}{self._foot(foot)}</div>",
            name,
        )

    def table(self, eyebrow: str, title: str, columns: list, rows: list,
              sub: str = "", foot: str = "", align_right: tuple = (-1,),
              name: str = "표") -> Path | None:
        """표. `rows` 의 각 칸은 **이미 HTML 로 만든 글자**다(`badge`·`money` 등).

        `align_right` 는 오른쪽 정렬할 칸 번호 (음수도 된다). 기본은 마지막 칸.
        ⚠️ 줄이 하나도 없으면 **그림을 만들지 않고 None 을 돌려준다.** 빈 표를
        블로그에 올리느니 그 자리에 이미지를 빼는 게 낫다.
        """
        if not rows:
            return None
        width = len(columns)
        right = {index % width for index in align_right if width}

        head = "".join(
            f"<th class='{'num' if i in right else ''}'>{esc(col)}</th>"
            for i, col in enumerate(columns)
        )
        body = "".join(
            "<tr>"
            + "".join(
                f"<td class='{'num' if i in right else ''}'>{cell}</td>"
                for i, cell in enumerate(row[:width])
            )
            + "</tr>"
            for row in rows
        )
        return self._shot(
            f"<div class='card'>{self._head(eyebrow, title, sub)}"
            f"<table><tr>{head}</tr>{body}</table>{self._foot(foot)}</div>",
            name,
        )

    def bar(self, eyebrow: str, title: str, bars: list, sub: str = "", foot: str = "",
            unit: str = "", name: str = "추이") -> Path | None:
        """막대 그래프. `bars` 는 `[(이름, 값, 덧말), ...]`.

        ⚠️ **0 부터 그리면 그래프가 아무 말도 못 한다.** 6.9 와 7.35 를 0 부터
        그리면 막대가 똑같아 보인다. 그래서 바닥을 올려 그리되, **올린 바닥값을
        그림 안에 적는다** — 안 적으면 차이를 뻥튀기해서 속이는 그림이 된다.

        값이 전부 같거나 하나뿐이면 눈금을 만들 수 없다. 그때는 같은 높이로
        그리고 축 문구를 빼 버린다.
        """
        items = [(str(b[0]), float(b[1]), (b[2] if len(b) > 2 else "")) for b in (bars or [])]
        if not items:
            return None

        values = [v for _, v, _ in items]
        low, high = min(values), max(values)

        # ⚠️ **음수가 있으면 그리지 않는다.** 막대는 바닥에서 위로 자라는데, -3 을
        #    그렇게 그리면 +5 보다 작은 **양수**처럼 보인다. 눈금을 적어 둬도
        #    보는 사람은 막대 길이로 읽는다. 증감은 표(`table` + `delta`)로 내는 게
        #    맞다. 0 아래로 내려가는 막대가 정말 필요해지면 그때 제대로 만든다.
        if low < 0:
            self.log(f"     막대 그래프를 건너뜁니다 — 음수가 섞여 있습니다 (최솟값 {low:g}). 표로 내세요")
            return None
        if high == low:
            heights = [62.0] * len(items)
            axis = ""
        else:
            floor = low - (high - low) * 0.8
            if low >= 0:
                floor = max(floor, 0.0)  # 양수뿐이면 0 아래로 내려가지 않는다
            span = high - floor or 1.0
            heights = [min(max((v - floor) / span * 78 + 8, 8.0), 100.0) for v in values]
            axis = (
                f"<div class='axis'>※ 세로축은 {floor:,.2f}{esc(unit)}부터 시작합니다</div>"
                if floor != 0
                else ""
            )

        drawn = "".join(
            f"<div class='bar'><div class='amt'>{value:,.4g}{esc(unit)}</div>"
            f"<div class='fill' style='height:{height:.0f}%'></div>"
            f"<div class='lb'>{esc(label)}"
            + (f"<br><small>{esc(note)}</small>" if note else "")
            + "</div></div>"
            for (label, value, note), height in zip(items, heights)
        )
        return self._shot(
            f"<div class='card'>{self._head(eyebrow, title, sub)}"
            f"<div class='bars'>{drawn}</div>{axis}{self._foot(foot)}</div>",
            name,
        )

"""양식(스킨) 10종 — 블로그마다 그림과 글을 다르게 만든다.

블로그 하나하나는 **자기 양식을 계속 쓴다.** 한 블로그 안에서 생김새가 일정한
건 정상이다(사람도 그렇게 쓴다). 위험한 건 **블로그 열다섯 개가 다 똑같아
보이는 것**이라, 여기서 갈라 놓는다.

양식 하나가 정하는 것:

  - 그림: 글꼴 · 색 · 폭 · 배치 · 인트로 비율
  - 글  : 문단 수 · 사진 수 · 섞는 차례 · 말투 · 숫자 적는 법

⚠️ **글꼴은 사슬 끝이 반드시 윈도우 기본 글꼴이어야 한다.** 나눔스퀘어나 Noto
   는 이 PC 에만 깔려 있다. 노트북에서 돌리면 없는 글꼴이라 글자가 네모로
   깨지는데, 사슬 끝을 맑은 고딕·바탕으로 잡아 두면 모양만 바뀌고 글은 멀쩡히
   나온다.

⚠️ **번호를 바꾸지 마라.** DB(`blog_profiles.skin`)에 번호가 적혀 있다. 3번을
   다른 모양으로 갈아 끼우면 그 양식을 쓰던 블로그가 하루아침에 바뀐다.
   새 양식은 **뒤에 11번으로 붙인다.**
"""
from __future__ import annotations

from dataclasses import dataclass, field

# 윈도우에 반드시 있는 글꼴 — 사슬 끝에 둔다
SAFE_GOTHIC = "'Malgun Gothic','맑은 고딕'"
SAFE_MYUNGJO = "Batang,'바탕'"


@dataclass(frozen=True)
class Skin:
    """양식 하나. **그림과 글을 같이** 정한다."""

    no: int
    name: str
    font: str
    accent: str
    accent_soft: str
    width: int
    intro: tuple[int, int]
    head: str  # plain | wide | band | rule | mast | pillar
    #: 글 쪽
    para: int
    shots: int
    order: str
    tone: str
    num: str  # 만원 | 원 | 띄
    dark: bool = False

    @property
    def ink(self) -> str:
        return "#f9fafb" if self.dark else "#111827"

    @property
    def paper(self) -> str:
        return "#111827" if self.dark else "#ffffff"

    @property
    def muted(self) -> str:
        return "#9ca3af" if self.dark else "#6b7280"

    @property
    def line(self) -> str:
        return "#374151" if self.dark else "#eef2f7"

    @property
    def soft(self) -> str:
        return "#1f2937" if self.dark else "#f8fafc"

    def money(self, value) -> str:
        """숫자 적는 법도 양식마다 다르다 (만원 단위로 받는다)."""
        try:
            number = float(value)
        except (TypeError, ValueError):
            return str(value)
        if self.num == "원":
            return f"{number * 10000:,.0f}원"
        text = f"{number:,.0f}" if number == int(number) else f"{number:,.1f}"
        return f"{text}만 원" if self.num == "띄" else f"{text}만원"


SKINS: list[Skin] = [
    Skin(1, "박스 카드", SAFE_GOTHIC, "#2563eb", "#60a5fa", 900, (900, 600),
         "plain", para=3, shots=2, order="글·사진·글·사진·글", tone="합니다체", num="만원"),
    Skin(2, "좌우 분할", f"'NanumSquare',{SAFE_GOTHIC}", "#0d9488", "#5eead4", 860, (900, 600),
         "wide", para=2, shots=3, order="사진·글·사진·글·사진", tone="해요체", num="원"),
    Skin(3, "상단 색 띠", f"'Noto Sans KR',{SAFE_GOTHIC}", "#4f46e5", "#a5b4fc", 920, (880, 660),
         "band", para=3, shots=2, order="사진·글·사진·글·글", tone="합니다체", num="만원"),
    Skin(4, "명조 미니멀", f"'Noto Serif KR',{SAFE_MYUNGJO}", "#b91c1c", "#fca5a5", 960, (960, 540),
         "rule", para=4, shots=1, order="글·글·사진·글·글", tone="간결체", num="만원"),
    Skin(5, "줄무늬", "Dotum,'돋움'", "#ea580c", "#fdba74", 880, (800, 800),
         "plain", para=2, shots=2, order="글·사진·글·사진", tone="해요체", num="원"),
    Skin(6, "왼쪽 색 기둥", "Gulim,'굴림'", "#0369a1", "#7dd3fc", 900, (900, 600),
         "pillar", para=3, shots=3, order="글·사진·글·사진·글·사진", tone="합니다체", num="띄"),
    Skin(7, "신문 제호", SAFE_MYUNGJO, "#334155", "#94a3b8", 940, (940, 560),
         "mast", para=4, shots=2, order="글·글·사진·글·사진", tone="간결체", num="만원"),
    Skin(8, "어두운 카드", f"'Malgun Gothic Semilight',{SAFE_GOTHIC}", "#fbbf24", "#fcd34d",
         880, (880, 880),
         "plain", para=2, shots=3, order="사진·글·사진·사진·글", tone="해요체", num="원",
         dark=True),
    Skin(9, "날짜 큰 숫자", f"'New Gulim',Gulim,'굴림'", "#7c3aed", "#c4b5fd", 900, (900, 600),
         "plain", para=3, shots=2, order="사진·글·글·사진·글", tone="합니다체", num="띄"),
    Skin(10, "원형 배지", f"'HY헤드라인M',Dotum,'돋움'", "#be185d", "#f9a8d4", 920, (920, 580),
         "plain", para=2, shots=2, order="사진·글·사진·글", tone="해요체", num="만원"),
]

_BY_NO = {s.no: s for s in SKINS}


def by_no(no) -> Skin:
    """번호로 찾는다. 모르는 번호면 1번으로 — 그림이 안 나오는 것보다 낫다."""
    try:
        return _BY_NO[int(no)]
    except (TypeError, ValueError, KeyError):
        return SKINS[0]


def rotate(index: int) -> Skin:
    """순번으로 돌려 준다 (0부터).

    ⚠️ **이걸 그때그때 계산해서 쓰면 안 된다.** 프로필 하나를 지우면 뒤에 있는
       것들 번호가 전부 밀려서, 어제까지 7번이던 블로그가 오늘 6번이 된다.
       새 프로필을 만들 때 **한 번 뽑아 DB 에 적어 두고**, 그 뒤로는 적힌 걸 쓴다.
    """
    return SKINS[index % len(SKINS)]


def next_free(used) -> Skin:
    """아직 적게 쓰인 양식을 하나 집어 준다. 새 프로필 만들 때 쓴다."""
    counts = {s.no: 0 for s in SKINS}
    for no in used or []:
        if int(no) in counts:
            counts[int(no)] += 1
    fewest = min(counts.values())
    return by_no(next(no for no in counts if counts[no] == fewest))


# ── 그림판 CSS ────────────────────────────────────────────
# ⚠️ `%` 서식을 쓰면 안 된다 — CSS 의 `width:100%` 를 서식으로 읽고 터진다.
#    그래서 `__이름__` 을 바꿔 끼우는 방식이다.
BASE_CSS = """
*{margin:0;padding:0;box-sizing:border-box}
body{background:__PAPER__;color:__INK__;font-family:__FONT__,sans-serif;
     -webkit-font-smoothing:antialiased}
.card{width:__W__px;padding:44px 48px;background:__PAPER__;color:__INK__}
.intro{width:__IW__px;height:__IH__px;background:__PAPER__;color:__INK__;overflow:hidden}

.eyebrow{font-size:19px;color:__ACCENT__;font-weight:700;letter-spacing:-.02em}
.title{font-size:40px;font-weight:800;margin-top:10px;letter-spacing:-.03em;line-height:1.22}
.sub{font-size:18px;color:__MUTED__;margin-top:10px}

.h-wide .eyebrow{color:__MUTED__;font-size:17px}
.h-wide .title{font-size:34px}
.h-band{background:__ACCENT__;margin:-44px -48px 0;padding:34px 48px 28px;color:#fff}
.h-band .eyebrow{color:#fff;opacity:.78;font-weight:600;font-size:16px}
.h-band .title{color:#fff;font-size:36px;font-weight:700;margin-top:6px}
.h-band .sub{color:#fff;opacity:.8}
.h-rule .eyebrow{color:__ACCENT__;font-size:16px;font-weight:600;letter-spacing:4px}
.h-rule .title{font-size:34px;font-weight:600;letter-spacing:-.5px}
.h-rule .rule{border-top:1px solid __INK__;margin-top:22px}
.h-mast{display:flex;justify-content:space-between;align-items:baseline;
        border-bottom:2px solid __INK__;padding-bottom:10px}
.h-mast span{font-size:20px;font-weight:700;letter-spacing:5px}
.h-mast em{font-style:normal;color:__MUTED__;font-size:14px}
.h-mast-title{text-align:center;font-size:38px;font-weight:700;margin-top:28px;
              letter-spacing:-.02em}
.h-pillar{border-left:10px solid __ACCENT__;padding-left:22px}
.h-pillar .title{font-size:34px;font-weight:700;margin-top:6px}

table{width:100%;border-collapse:collapse;margin-top:18px}
th,td{padding:15px 12px;text-align:left;font-size:18px;border-bottom:1px solid __LINE__;
      word-break:keep-all}
th{font-size:15px;color:__MUTED__;font-weight:600;background:__SOFT__}
td.num,th.num{text-align:right}
td.num{font-weight:800;font-size:20px}

.bars{margin-top:30px;display:flex;align-items:flex-end;gap:26px;height:230px}
.bar{flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;
     justify-content:flex-end;height:100%}
.bar .amt{font-size:17px;font-weight:800;margin-bottom:8px}
.bar .fill{width:100%;border-radius:10px 10px 0 0;
           background:linear-gradient(180deg,__ACCENT_SOFT__,__ACCENT__)}
.bar .lb{font-size:16px;color:__MUTED__;margin-top:10px;text-align:center;line-height:1.4}
.bar .lb small{font-size:13px}

.badge{display:inline-block;color:#fff;font-size:13px;font-weight:700;padding:4px 10px;
       border-radius:7px;margin-right:7px;vertical-align:2px}
.was{color:__MUTED__;text-decoration:line-through;font-size:17px;font-weight:600}
.arrow{color:__MUTED__;font-size:17px;padding:0 8px}
.up{color:#dc2626}.down{color:#2563eb}.flat{color:__MUTED__}
.axis{margin-top:14px;font-size:14px;color:__MUTED__}
.foot{margin-top:16px;font-size:14px;color:__MUTED__;line-height:1.6}
"""

# 양식마다 다른 **대표 카드** 배치
STAT_CSS = {
    1: """
.st1{display:flex;gap:14px;margin-top:28px}
.st1 .b{flex:1;min-width:0;background:__SOFT__;border:1px solid __LINE__;border-radius:14px;
        padding:20px 22px}
.st1 .k{font-size:15px;color:__MUTED__}
.st1 .v{font-size:28px;font-weight:800;margin-top:6px;word-break:keep-all}
.st1 .d{font-size:15px;font-weight:700;margin-top:4px;color:__MUTED__}
""",
    2: """
.st2{display:flex;align-items:flex-end;gap:36px;margin-top:20px}
.st2 .hero .v{font-size:60px;font-weight:800;color:__ACCENT__;line-height:1}
.st2 .hero .k{color:__MUTED__;font-size:16px;margin-top:8px}
.st2 .side{display:flex;gap:28px;padding-bottom:10px}
.st2 .side .k{color:__MUTED__;font-size:14px}
.st2 .side .v{font-size:26px;font-weight:700;margin-top:4px}
""",
    3: """
.st3{display:flex;margin-top:28px}
.st3 .b{flex:1;border-left:3px solid __LINE__;padding:4px 0 4px 18px}
.st3 .b:first-child{border-left:none;padding-left:0}
.st3 .k{color:__MUTED__;font-size:14px}
.st3 .v{font-size:30px;font-weight:700;margin-top:6px}
.st3 .d{color:__MUTED__;font-size:14px;margin-top:4px}
""",
    4: """
.st4{margin-top:4px}
.st4 .r{display:flex;justify-content:space-between;align-items:baseline;padding:16px 2px;
        border-bottom:1px solid __LINE__}
.st4 .k{color:__MUTED__;font-size:17px}
.st4 .v{font-size:30px;font-weight:600;color:__ACCENT__}
""",
    5: """
.st5{margin-top:22px}
.st5 .r{display:flex;justify-content:space-between;align-items:center;padding:13px 16px;
        font-size:17px}
.st5 .r:nth-child(odd){background:__SOFT__}
.st5 .v{font-size:22px;font-weight:700}
""",
    6: """
.st6{display:flex;gap:34px;margin-top:26px}
.st6 .k{color:__MUTED__;font-size:13px}
.st6 .v{font-size:26px;font-weight:700;color:__ACCENT__;margin-top:4px}
""",
    7: """
.st7{display:flex;border-top:1px solid __LINE__;margin-top:26px;padding-top:22px}
.st7 .b{flex:1;text-align:center}
.st7 .k{color:__MUTED__;font-size:14px}
.st7 .v{font-size:28px;font-weight:700;color:__ACCENT__;margin-top:6px}
""",
    8: """
.st8{display:flex;gap:16px;margin-top:28px}
.st8 .b{flex:1;background:__SOFT__;border-radius:12px;padding:18px 20px}
.st8 .k{color:__MUTED__;font-size:13px}
.st8 .v{font-size:26px;font-weight:700;color:__ACCENT__;margin-top:6px}
""",
    9: """
.st9{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:26px}
.st9 .b{background:__SOFT__;border:1px solid __LINE__;border-radius:10px;padding:16px 18px}
.st9 .k{color:__MUTED__;font-size:13px}
.st9 .v{font-size:26px;font-weight:700;color:__ACCENT__;margin-top:4px}
.day-tag{float:right;font-size:52px;font-weight:800;color:__ACCENT__;line-height:.9;opacity:.9}
""",
    10: """
.st10{display:flex;gap:22px;margin-top:28px}
.st10 .b{flex:1;text-align:center}
.st10 .v{display:flex;align-items:center;justify-content:center;width:110px;height:110px;
         margin:0 auto;border-radius:50%;background:__ACCENT__;color:#fff;font-size:26px;
         font-weight:700;word-break:keep-all;padding:6px}
.st10 .k{color:__MUTED__;font-size:15px;margin-top:10px}
""",
}

# 양식마다 다른 **인트로** 배치
INTRO_CSS = {
    1: """
.in1{padding:58px 60px;display:flex;flex-direction:column;justify-content:center}
.in1 .eb{color:__ACCENT__;font-size:22px;font-weight:800;letter-spacing:2px}
.in1 h1{font-size:__T1__px;font-weight:800;line-height:1.25;margin-top:18px}
.in1 .ul{width:120px;height:10px;background:__ACCENT__;border-radius:5px;margin-top:28px}
.in1 .dt{color:__MUTED__;font-size:22px;margin-top:22px}
""",
    2: """
.in2{display:flex}
.in2 .left{width:34%;background:__ACCENT__;color:#fff;display:flex;flex-direction:column;
           align-items:center;justify-content:center;gap:10px}
.in2 .left span{font-size:46px;font-weight:800;letter-spacing:6px}
.in2 .left em{font-style:normal;font-size:26px;opacity:.85}
.in2 .right{flex:1;padding:56px 48px;display:flex;flex-direction:column;justify-content:center}
.in2 .eb{color:__ACCENT__;font-size:20px;font-weight:800}
.in2 h1{font-size:__T2__px;font-weight:800;line-height:1.3;margin-top:14px}
.in2 .dt{color:__MUTED__;font-size:24px;margin-top:18px}
""",
    3: """
.in3{display:flex;flex-direction:column}
.in3 .band{height:34%;background:__ACCENT__;color:#fff;display:flex;align-items:center;
           justify-content:center}
.in3 .band .eb{font-size:26px;font-weight:700;letter-spacing:3px}
.in3 .low{flex:1;padding:46px 50px;display:flex;flex-direction:column;justify-content:center}
.in3 h1{font-size:__T1__px;font-weight:700;line-height:1.3}
.in3 .dt{color:__MUTED__;font-size:23px;margin-top:20px}
""",
    4: """
.in4{display:flex;align-items:center;padding:0 70px}
.in4 .eb{color:__ACCENT__;font-size:20px;letter-spacing:6px;font-weight:600}
.in4 hr{border:0;border-top:1px solid __INK__;width:150px;margin:20px 0}
.in4 h1{font-size:__T1__px;font-weight:600;letter-spacing:-1px;line-height:1.3}
.in4 .dt{color:__MUTED__;font-size:24px;margin-top:14px}
""",
    5: """
.in5{background:repeating-linear-gradient(135deg,#fff7ed 0 28px,#ffedd5 28px 56px);
     display:flex;align-items:center}
.in5 .belt{background:#fff;width:100%;padding:52px 56px;border-top:8px solid __ACCENT__;
           border-bottom:8px solid __ACCENT__}
.in5 .eb{color:__ACCENT__;font-size:21px;font-weight:700}
.in5 h1{font-size:__T2__px;font-weight:700;margin-top:16px;line-height:1.3}
.in5 .dt{color:__MUTED__;font-size:23px;margin-top:16px}
""",
    6: """
.in6{display:flex}
.in6 .bar{width:40px;background:__ACCENT__;flex:none}
.in6 .main{flex:1;padding:56px 54px;display:flex;flex-direction:column;justify-content:center}
.in6 .eb{color:__ACCENT__;font-size:21px;font-weight:700}
.in6 h1{font-size:__T1__px;font-weight:700;line-height:1.26;margin-top:16px}
.in6 .dt{color:__MUTED__;font-size:22px;margin-top:20px}
""",
    7: """
.in7{padding:44px 54px;display:flex;flex-direction:column;justify-content:center;
     text-align:center}
.in7 .head{border-top:3px solid __INK__;border-bottom:1px solid __INK__;padding:12px 0;
           margin-bottom:34px}
.in7 .head span{font-size:26px;font-weight:700;letter-spacing:12px}
.in7 h1{font-size:__T1__px;font-weight:700;letter-spacing:-1px;line-height:1.3}
.in7 .dt{font-size:25px;color:__MUTED__;margin-top:14px}
.in7 .rule{width:70px;height:3px;background:__ACCENT__;margin:28px auto 0}
.in7 .date{color:__MUTED__;font-size:19px;margin-top:16px}
""",
    8: """
.in8{padding:62px 58px;display:flex;flex-direction:column;justify-content:center}
.in8 .eb{color:__ACCENT__;font-size:22px;font-weight:700;letter-spacing:3px}
.in8 h1{font-size:__T1__px;font-weight:600;line-height:1.3;margin-top:24px}
.in8 h1 em{font-style:normal;color:__ACCENT__}
.in8 .dt{color:__MUTED__;font-size:22px;margin-top:30px}
""",
    9: """
.in9{position:relative;overflow:hidden;display:flex;align-items:center}
.in9 .ghost{position:absolute;right:28px;bottom:-26px;font-size:200px;font-weight:800;
            color:__ACCENT__;opacity:.13;line-height:1}
.in9 .fg{position:relative;padding:0 56px}
.in9 .eb{color:__ACCENT__;font-size:21px;font-weight:700}
.in9 h1{font-size:__T2__px;font-weight:700;line-height:1.28;margin-top:14px}
.in9 .dt{color:__MUTED__;font-size:23px;margin-top:18px}
""",
    10: """
.in10{display:flex;align-items:center;gap:40px;padding:0 54px}
.in10 .badge2{width:190px;height:190px;border-radius:50%;background:__ACCENT__;color:#fff;
              flex:none;display:flex;align-items:center;justify-content:center;
              font-size:52px;font-weight:700}
.in10 .eb{color:__ACCENT__;font-size:21px;font-weight:700}
.in10 h1{font-size:__T2__px;font-weight:700;line-height:1.28;margin-top:12px}
.in10 .dt{color:__MUTED__;font-size:21px;margin-top:16px}
""",
}


def css(skin: Skin, title_len: int = 12) -> str:
    """이 양식의 CSS 를 통째로 만든다.

    `title_len` 은 인트로에 박을 **제목 글자 수**다. 길면 글자를 줄여서 넘치지
    않게 한다 — 안 줄이면 글자가 상자 밖으로 삐져나온다.
    """
    big = 62 if title_len <= 14 else 52 if title_len <= 20 else 44 if title_len <= 28 else 38
    extra = _DARK_EXTRA if skin.dark else ""
    return (
        (BASE_CSS + STAT_CSS[skin.no] + INTRO_CSS[skin.no] + extra)
        .replace("__FONT__", skin.font)
        .replace("__ACCENT_SOFT__", skin.accent_soft)
        .replace("__ACCENT__", skin.accent)
        .replace("__PAPER__", skin.paper)
        .replace("__INK__", skin.ink)
        .replace("__MUTED__", skin.muted)
        .replace("__LINE__", skin.line)
        .replace("__SOFT__", skin.soft)
        .replace("__W__", str(skin.width))
        .replace("__IW__", str(skin.intro[0]))
        .replace("__IH__", str(skin.intro[1]))
        .replace("__T1__", str(big))
        .replace("__T2__", str(big - 6))
    )


# ⚠️ 어두운 양식에서는 **짙은 통신사 배지가 배경에 묻힌다** (KT 는 거의 검정이다).
#    색을 바꾸면 통신사 색이 아니게 되니, 얇은 테두리만 둘러 띄운다.
_DARK_EXTRA = ".badge{box-shadow:0 0 0 1px rgba(255,255,255,.4)}"



# ── HTML 만들기 ───────────────────────────────────────────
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


def head_html(skin: Skin, eyebrow: str, title: str, sub: str = "", tag: str = "") -> str:
    """카드 머리말. 양식마다 생김새가 다르다 (표·그래프도 같이 쓴다)."""
    eb = f"<div class='eyebrow'>{esc(eyebrow)}</div>" if eyebrow else ""
    tt = f"<div class='title'>{esc(title)}</div>"
    sb = f"<div class='sub'>{esc(sub)}</div>" if sub else ""

    if skin.head == "band":
        return f"<div class='h-band'>{eb}{tt}{sb}</div>"
    if skin.head == "rule":
        return f"<div class='h-rule'>{eb}{tt}{sb}<div class='rule'></div></div>"
    if skin.head == "mast":
        return (f"<div class='h-mast'><span>{esc(eyebrow)}</span>"
                f"<em>{esc(sub)}</em></div>"
                f"<div class='title h-mast-title'>{esc(title)}</div>")
    if skin.head == "pillar":
        return f"<div class='h-pillar'>{eb}{tt}{sb}</div>"
    if skin.head == "wide":
        return f"<div class='h-wide'>{eb}{tt}{sb}</div>"
    # plain — 9번만 날짜를 크게 띄운다
    day = f"<div class='day-tag'>{esc(tag)}</div>" if (skin.no == 9 and tag) else ""
    return f"{day}{eb}{tt}{sb}"


def _kv(item) -> tuple[str, str, str]:
    key, value = esc(item[0]), item[1]
    note = esc(item[2]) if len(item) > 2 and item[2] else ""
    return key, str(value), note


def stat_html(skin: Skin, stats: list) -> str:
    """대표 카드의 숫자 부분. **양식마다 배치가 다르다.**

    ⚠️ 넷을 넘으면 칸이 좁아 글자가 깨진다. 넘치면 앞의 넷만 쓴다.
    """
    items = [_kv(item) for item in (stats or [])[:4]]
    if not items:
        return ""
    no = skin.no

    if no == 1:
        cells = "".join(f"<div class='b'><div class='k'>{k}</div><div class='v'>{v}</div>"
                        + (f"<div class='d'>{d}</div>" if d else "") + "</div>"
                        for k, v, d in items)
        return f"<div class='st1'>{cells}</div>"
    if no == 2:
        k, v, _ = items[0]
        side = "".join(f"<div><div class='k'>{a}</div><div class='v'>{b}</div></div>"
                       for a, b, _ in items[1:3])
        return (f"<div class='st2'><div class='hero'><div class='v'>{v}</div>"
                f"<div class='k'>{k}</div></div><div class='side'>{side}</div></div>")
    if no == 3:
        cells = "".join(f"<div class='b'><div class='k'>{k}</div><div class='v'>{v}</div>"
                        + (f"<div class='d'>{d}</div>" if d else "") + "</div>"
                        for k, v, d in items)
        return f"<div class='st3'>{cells}</div>"
    if no == 4:
        rows = "".join(f"<div class='r'><span class='k'>{k}</span>"
                       f"<span class='v'>{v}</span></div>" for k, v, _ in items)
        return f"<div class='st4'>{rows}</div>"
    if no == 5:
        rows = "".join(f"<div class='r'><span class='k'>{k}</span>"
                       f"<span class='v'>{v}</span></div>" for k, v, _ in items)
        return f"<div class='st5'>{rows}</div>"
    if no == 6:
        cells = "".join(f"<div><div class='k'>{k}</div><div class='v'>{v}</div></div>"
                        for k, v, _ in items)
        return f"<div class='st6'>{cells}</div>"
    if no == 7:
        cells = "".join(f"<div class='b'><div class='k'>{k}</div><div class='v'>{v}</div></div>"
                        for k, v, _ in items)
        return f"<div class='st7'>{cells}</div>"
    if no == 8:
        cells = "".join(f"<div class='b'><div class='k'>{k}</div><div class='v'>{v}</div></div>"
                        for k, v, _ in items)
        return f"<div class='st8'>{cells}</div>"
    if no == 9:
        cells = "".join(f"<div class='b'><div class='k'>{k}</div><div class='v'>{v}</div></div>"
                        for k, v, _ in items)
        return f"<div class='st9'>{cells}</div>"
    cells = "".join(f"<div class='b'><div class='v'>{v}</div><div class='k'>{k}</div></div>"
                    for k, v, _ in items)
    return f"<div class='st10'>{cells}</div>"


def intro_html(skin: Skin, brand: str, title: str, sub: str = "",
               tag: str = "", date: str = "") -> str:
    """인트로 — **제목을 박은 첫 장.** 글 맨 앞에 넣는다."""
    no = skin.no
    b, t = esc(brand), esc(title)
    s, g, d = esc(sub), esc(tag), esc(date)

    if no == 1:
        return (f"<div class='intro in1'><p class='eb'>{b}</p><h1>{t}</h1>"
                f"<div class='ul'></div><p class='dt'>{s or d}</p></div>")
    if no == 2:
        return (f"<div class='intro in2'><div class='left'><span>{b}</span>"
                f"<em>{g or d}</em></div><div class='right'><p class='eb'>{d or g}</p>"
                f"<h1>{t}</h1><p class='dt'>{s}</p></div></div>")
    if no == 3:
        return (f"<div class='intro in3'><div class='band'><p class='eb'>{b}</p></div>"
                f"<div class='low'><h1>{t}</h1><p class='dt'>{s or d}</p></div></div>")
    if no == 4:
        return (f"<div class='intro in4'><div><p class='eb'>{b}</p><hr><h1>{t}</h1>"
                f"<p class='dt'>{s or d}</p><hr></div></div>")
    if no == 5:
        return (f"<div class='intro in5'><div class='belt'>"
                f"<p class='eb'>{b}{(' · ' + g) if g else ''}</p>"
                f"<h1>{t}</h1><p class='dt'>{s or d}</p></div></div>")
    if no == 6:
        return (f"<div class='intro in6'><div class='bar'></div><div class='main'>"
                f"<p class='eb'>{b}</p><h1>{t}</h1><p class='dt'>{s or d}</p></div></div>")
    if no == 7:
        return (f"<div class='intro in7'><div class='head'><span>{b}</span></div>"
                f"<h1>{t}</h1><p class='dt'>{s}</p><div class='rule'></div>"
                f"<p class='date'>{d}</p></div>")
    if no == 8:
        tail = f"<br><em>{s}</em>" if s else ""
        return (f"<div class='intro in8'><p class='eb'>{b}</p><h1>{t}{tail}</h1>"
                f"<p class='dt'>{d}</p></div>")
    if no == 9:
        ghost = f"<div class='ghost'>{g}</div>" if g else ""
        return (f"<div class='intro in9'>{ghost}<div class='fg'><p class='eb'>{b}</p>"
                f"<h1>{t}</h1><p class='dt'>{s or d}</p></div></div>")
    return (f"<div class='intro in10'><div class='badge2'>{g or b}</div>"
            f"<div class='txt'><p class='eb'>{b}</p><h1>{t}</h1>"
            f"<p class='dt'>{s or d}</p></div></div>")

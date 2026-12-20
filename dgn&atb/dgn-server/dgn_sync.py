#!/usr/bin/env python3
"""당근광고 구글 시트 → CRM 전송 (서버용). systemd 타이머가 1분마다 한 번씩 부른다.

노트북 실행기(dgn-atb-program)의 당근 작업을 서버로 옮긴 것 (2026-12-16). 다른 점:
  - '누가 열어본 시트' 가 아니라 **내용이 바뀐 시트**를 본다 — 아무도 시트를 안 열어도 들어온다
  - 파이썬 기본 모듈만 쓴다 — 서버에 설치할 것이 없다
  - 로그에 고객 이름·전화를 남기지 않는다

회사마다 확인한 시각을 따로 두고 전부 보냈을 때만 넘긴다. 못 보낸 시트는 다음 번에 다시 보낸다.
시트 전체를 보내도 CRM 이 처음 보는 행만 받으므로 중복되지 않는다 (노트북과 같이 돌아도 된다).

폴더: dgn_sync.py · tokens/token-{top,rich,with}.json · state.json
실행: python3 dgn_sync.py            한 번 확인 (실패가 있으면 종료 코드 1)
      python3 dgn_sync.py --dry-run  CRM 에 보내지 않고 보낼 시트만 본다
"""
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE = Path(os.environ.get("DGN_HOME") or Path(__file__).resolve().parent)
STATE = BASE / "state.json"
KEYWORD = "[당근광고]"
COLUMNS = ("응답 일시", "이름", "연락처")
# 구글이 '바뀐 시각' 을 늦게 알려 줄 때가 있어 조금 겹쳐 본다. 내용이 같으면 다시 보내지 않는다
OVERLAP = timedelta(minutes=30)
ROUTES = {
    "top": "https://adpeak.kr/api/leads/danggeun/sheet",
    "rich": "https://richby.co.kr/api/leads/danggeun/sheet",
    "with": "https://withby.kr/api/leads/danggeun/sheet",
}


def http(url, *, data=None, headers=None, timeout=30):
    """JSON 을 주고받는다. 200 이 아니거나 JSON 이 아니면 예외."""
    req = urllib.request.Request(url, data=data, headers={"User-Agent": "dgn-sync", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as res:
            status, body = res.status, res.read()
    except urllib.error.HTTPError as e:
        detail = e.read(300).decode("utf-8", "replace").replace("\n", " ")
        raise RuntimeError(f"HTTP {e.code} {urllib.parse.urlsplit(url).netloc}: {detail}") from None
    if status != 200:
        raise RuntimeError(f"HTTP {status} {urllib.parse.urlsplit(url).netloc}")
    try:
        return json.loads(body)
    except ValueError:
        raise RuntimeError(f"JSON 이 아닌 응답: {urllib.parse.urlsplit(url).netloc}") from None


def login(name):
    """저장해 둔 구글 로그인으로 이번에 쓸 출입증을 받는다."""
    path = BASE / "tokens" / f"token-{name}.json"
    if not path.exists():
        raise RuntimeError(f"구글 로그인 파일이 없음 ({path.name})")
    t = json.loads(path.read_text(encoding="utf-8"))
    form = {k: t[k] for k in ("client_id", "client_secret", "refresh_token")}
    got = http(
        "https://oauth2.googleapis.com/token",
        data=urllib.parse.urlencode({**form, "grant_type": "refresh_token"}).encode(),
    )
    return {"Authorization": f"Bearer {got['access_token']}"}


def changed_sheets(auth, since):
    """since 뒤에 내용이 바뀐 [당근광고] 시트 전부."""
    params = {
        "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false"
             f" and modifiedTime > '{since.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%S}'",
        "orderBy": "modifiedTime",
        "fields": "nextPageToken,files(id,name)",
        "pageSize": "200",
    }
    out = []
    while True:
        got = http("https://www.googleapis.com/drive/v3/files?" + urllib.parse.urlencode(params), headers=auth)
        out += [f for f in got.get("files", []) if KEYWORD in f["name"]]
        if not got.get("nextPageToken"):
            return out
        params["pageToken"] = got["nextPageToken"]


def read_rows(auth, sheet_id):
    """첫 번째 탭의 [응답 일시, 이름, 연락처] 줄들 (첫 줄은 칸 이름). 빈 시트면 []."""
    api = f"https://sheets.googleapis.com/v4/spreadsheets/{sheet_id}"
    tabs = http(f"{api}?fields=sheets.properties(title,index)", headers=auth)["sheets"]
    title = min((t["properties"] for t in tabs), key=lambda p: p.get("index", 0))["title"]
    rng = urllib.parse.quote("'" + title.replace("'", "''") + "'", safe="")
    rows = http(f"{api}/values/{rng}", headers=auth).get("values", [])
    if not any(str(c).strip() for r in rows for c in r):
        return []
    missing = [c for c in COLUMNS if c not in rows[0]]
    if missing:
        raise RuntimeError(f"시트 첫 줄에 '{', '.join(missing)}' 칸이 없음")
    cols = [rows[0].index(c) for c in COLUMNS]
    # 구글은 뒤쪽 빈 칸을 잘라서 준다
    return [[str(r[i]) if i < len(r) else "" for i in cols] for r in rows]


def send(route, title, rows):
    body = json.dumps({"targetText": title, "excelData": rows}, ensure_ascii=False).encode()
    got = http(route, data=body, headers={"Content-Type": "application/json"}, timeout=60)
    if not isinstance(got, dict) or got.get("ok") is not True:
        raise RuntimeError("CRM 응답이 예상과 다름")
    if got.get("failed"):
        raise RuntimeError(f"CRM 이 {got['failed']}행을 저장하지 못함")
    return got


def sync(name, st, dry):
    """회사 하나. 모두 됐으면 True. st 는 이 회사의 상태 (바꿔서 돌려놓는다)."""
    started = datetime.now(timezone.utc)
    # 처음 켤 때는 지금부터 — 지난 것을 거슬러 올라가 보내지 않는다
    # (첫 실행이 실패해도 이 시각은 남긴다 — 그 사이 들어온 것을 놓치지 않게)
    checked = datetime.fromisoformat(st.setdefault("checked", started.isoformat()))
    sent = st.setdefault("sent", {})
    try:
        auth = login(name)
        sheets = changed_sheets(auth, checked - OVERLAP)
    except Exception as e:
        print(f"[{name}] 실패: {e}")
        return False

    ok = True
    for f in sheets:
        title = f["name"].replace(KEYWORD, "").strip()
        try:
            rows = read_rows(auth, f["id"])
            if len(rows) < 2:
                continue
            digest = hashlib.sha256(json.dumps([title, rows]).encode()).hexdigest()[:24]
            if sent.get(f["id"]) == digest:
                continue
            if dry:
                print(f"[{name}] (시험) {title}: {len(rows) - 1}행")
                continue
            got = send(ROUTES[name], title, rows)
            sent[f["id"]] = digest
            print(f"[{name}] {title}: 전체 {got.get('rows')}행 · 새 고객 {got.get('created')} · 현장 미정 {got.get('pending')}"
                  f" · 중복 {got.get('duplicate')} · 번호 오류 {got.get('invalid')} · 이미 받음 {got.get('seen')}")
        except Exception as e:
            ok = False
            print(f"[{name}] {title} 실패: {e}")
    if ok and not dry:
        st["checked"] = started.isoformat()
    return ok


def main():
    dry = "--dry-run" in sys.argv
    state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
    failed = [n for n in ROUTES if not sync(n, state.setdefault(n, {}), dry)]
    if not dry:
        tmp = STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(STATE)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

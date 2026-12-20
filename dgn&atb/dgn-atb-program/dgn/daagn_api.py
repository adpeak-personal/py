import os
import sys
import time
import gspread
import requests
from datetime import datetime, timezone, timedelta
from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request, AuthorizedSession
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

# 체크포인트(last_check_time.txt) 읽기/쓰기 — 원본 dgn_scrap/func.py 에서 이것만 떼어온 것
from checkpoint import read_last_check_time, write_last_check_time, parse_mail_date

# 1. 접근 권한 범위(Scope) 설정
SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.readonly"  # 내 드라이브 파일 목록을 읽기 위한 권한
]

# 자격증명 파일 위치. 실행 위치(CWD)와 무관하게 dgn/ 폴더로 고정.
# exe 로 묶였으면 exe 옆 dgn/ (임시 추출 폴더에 토큰을 쓰지 않도록)
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.join(os.path.dirname(sys.executable), "dgn")
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 여러 계정 지원: 계정마다 OAuth 클라이언트 시크릿과 토큰 파일을 짝으로 둠
# (토큰이 곧 "로그인된 계정"이므로 계정마다 토큰 파일을 반드시 분리)
ACCOUNTS = [
    # 세 회사 모두 peak-crm(바바웍스)으로 넘어갔다 (위드 2026-11, 탑·리치 2026-12-09).
    # 시트 전체를 보내면 peak-crm 이 새 행만 받는다. 회사는 주소(도메인)로 가린다.
    # 예전 탑·리치 입구: https://api.adpeak.kr/zapier/dgn/topby · https://api.richby.co.kr/zapier/dgn/richby
    {"name": "top",  "secrets": "daggn-top.json",  "token": "token-top.json",  "route": "https://adpeak.kr/api/leads/danggeun/sheet"},
    {"name": "rich", "secrets": "daggn-rich.json", "token": "token-rich.json", "route": "https://richby.co.kr/api/leads/danggeun/sheet"},
    {"name": "with", "secrets": "daggn-with.json", "token": "token-with.json", "route": "https://withby.kr/api/leads/danggeun/sheet"},
]

# 한국 표준시 (Drive의 UTC 시각을 현재 시간대에 맞춰 보정하기 위함)
KST = timezone(timedelta(hours=9))

# 이 키워드가 제목에 포함된 시트만 열어서 데이터를 확인
AD_KEYWORD = "[당근광고]"

def _parse_drive_time(s):
    """Drive의 UTC 시각 문자열(...Z)을 KST 기준 datetime으로 변환. 없으면 None."""
    if not s:
        return None
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(KST)

def load_checkpoint_time(name):
    """계정별 기준 시각을 KST datetime으로 반환. 실패 시 None.

    예전엔 세 계정이 'dgnmail' 하나를 같이 썼다 — 계정별 값이 아직 없으면 그걸 이어받는다.
    """
    try:
        raw = read_last_check_time(f"dgnmail_{name}", default=read_last_check_time("dgnmail"))
        # parse_mail_date는 로컬(KST) 기준 naive datetime을 돌려주므로 KST 표시만 부여
        return parse_mail_date(raw).replace(tzinfo=KST)
    except Exception as e:
        print(f"체크포인트(last_check_time.txt) 로드 실패, 시간 필터 없이 진행: {e}")
        return None

def save_checkpoint(name, when):
    """계정별 기준 시각을 'MM.DD HH:MM' 으로 남긴다."""
    write_last_check_time(when.strftime("%m.%d %H:%M"), key=f"dgnmail_{name}")

def get_credentials(account):
    """계정별 토큰/시크릿으로 인증 자격증명을 반환. 최초 1회는 브라우저 로그인."""
    secrets_path = os.path.join(BASE_DIR, account["secrets"])
    token_path = os.path.join(BASE_DIR, account["token"])

    creds = None
    # 이전에 로그인해서 발급받은 토큰이 있는지 확인
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)

    # 저장된 토큰이 없거나 만료된 경우 재인증
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            # 해당 계정의 OAuth 클라이언트 시크릿으로 로그인을 진행합니다.
            flow = InstalledAppFlow.from_client_secrets_file(
                secrets_path, SCOPES
            )
            # 로컬에서 브라우저를 열어 인증을 진행합니다 (최초 1회만 실행됨)
            creds = flow.run_local_server(port=0)

        # 다음 실행 시에는 로그인을 건너뛸 수 있도록 토큰을 파일로 저장합니다.
        with open(token_path, "w") as token:
            token.write(creds.to_json())

    return creds

def authenticate_all():
    """모든 계정의 인증을 미리 완료 (계정마다 브라우저 로그인 최초 1회)."""
    for account in ACCOUNTS:
        print(f"[{account['name']}] 계정 인증 확인 중...")
        try:
            get_credentials(account)
            print(f"[{account['name']}] 인증 완료")
        except Exception as e:
            print(f"[{account['name']}] 인증 실패: {e}")

def get_gspread_client(account=None):
    return gspread.authorize(get_credentials(account or ACCOUNTS[0]))

def list_recent_spreadsheets(creds, limit=20):
    """내가 마지막으로 열어본 순(viewedByMeTime desc)으로 스프레드시트 목록을 반환."""
    session = AuthorizedSession(creds)
    resp = session.get(
        "https://www.googleapis.com/drive/v3/files",
        params={
            "q": "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false",
            "orderBy": "viewedByMeTime desc",
            "fields": "files(id,name,viewedByMeTime)",
            "pageSize": limit,
        },
    )
    if not resp.ok:
        # Google이 보내주는 상세 사유(예: Drive API 미활성 = SERVICE_DISABLED)를 그대로 노출
        raise RuntimeError(f"Drive API 오류 {resp.status_code}: {resp.text}")
    return resp.json().get("files", [])

def monitor_spreadsheets() -> bool:
    """등록된 모든 계정을 순회하며 스프레드시트를 확인. 하나라도 실패하면 False."""
    failed = []
    for account in ACCOUNTS:
        print(f"\n########## [{account['name']}] 계정 확인 ##########")
        if not monitor_account(account):
            failed.append(account["name"])

    if failed:
        print(f"\n✗ 실패한 계정: {', '.join(failed)}")
    return not failed

def monitor_account(account) -> bool:
    """해당 계정의 스프레드시트를 확인/전송. 조회·전송이 모두 됐으면 True.

    기준 시각은 계정마다 따로 두고, 전부 보냈을 때만 넘긴다. 하나라도 못 보냈으면 그대로 둬서
    다음 실행(5분 뒤)에 다시 보낸다 — CRM 이 이미 받은 행은 건너뛰므로 또 보내도 중복되지 않는다.
    """
    name = account["name"]
    # 확인을 시작한 시각 — 도는 사이에 열린 시트를 놓치지 않게 끝난 시각이 아니라 이걸 남긴다
    started = datetime.now()
    try:
        creds = get_credentials(account)
        client = gspread.authorize(creds)

        # 1. 내가 마지막으로 열어본 순으로 스프레드시트 목록 가져오기
        print("최근 열어본 스프레드시트 목록을 불러오는 중...")
        files = list_recent_spreadsheets(creds, limit=20)

        # 제목에 [당근광고]가 포함된 시트만 대상으로 필터링
        files = [f for f in files if AD_KEYWORD in f.get("name", "")]

        # 기준 시각 이후에 열어본 것까지만 대상으로 필터링
        checkpoint = load_checkpoint_time(name)
        if checkpoint:
            print(f"기준 시각: {checkpoint.strftime('%Y-%m-%d %H:%M')} 이후만 검색")
            files = [
                f for f in files
                if (_parse_drive_time(f.get("viewedByMeTime")) or datetime.min.replace(tzinfo=KST)) >= checkpoint
            ]
    except RefreshError as e:
        print(f"[{name}] 구글 로그인이 풀림: {e}")
        print(f"  → dgn/{account['token']} 을 지우고 [지금 실행] 을 누르면 로그인 창이 뜹니다")
        return False
    except Exception as e:
        # 인터넷 끊김·구글 로그인 풀림 등 — 목록도 못 봤으니 실패다
        print(f"[{name}] 에러 발생: {e}")
        return False

    if not files:
        print("조회 가능한 스프레드시트가 없습니다.")
        return True

    print(f"총 {len(files)}개 (내가 마지막으로 열어본 순)\n")

    # 2. 각 시트에서 데이터를 읽어 해당 사이트로 전송
    failed = 0
    for f in files:
        viewed = _parse_drive_time(f.get("viewedByMeTime"))
        viewed_str = viewed.strftime("%Y-%m-%d %H:%M:%S") if viewed else "-"
        print(f"■ {f['name']} (열어본 시각: {viewed_str}, ID: {f['id']})")
        try:
            send_sheet(client, account, f)
        except Exception as e:
            failed += 1
            print(f"  └ 실패: {e}")
        print("-" * 50)

    if failed:
        print(f"[{name}] {len(files)}개 중 {failed}개 실패 — 다음 실행에서 다시 보냅니다")
        return False
    save_checkpoint(name, started)
    return True

def send_sheet(client, account, f):
    """시트 하나를 읽어 CRM 으로 보낸다. 못 보냈으면 예외 (부르는 쪽이 실패로 센다)."""
    # ID로 시트를 열고 첫 번째 워크시트 선택
    worksheet = client.open_by_key(f['id']).get_worksheet(0)
    # 데이터가 있는 행까지 전부 읽기 (뒤쪽 빈 행은 자동으로 제외됨)
    rows = worksheet.get_all_values()
    if not any(any(cell.strip() for cell in row) for row in rows):
        print("  └ 빈 시트 — 보낼 것 없음")
        return

    # 시트마다 컬럼 순서가 다를 수 있어(이름/연락처가 뒤로 밀린 시트도 있음)
    # 헤더에서 필요한 3개 컬럼 위치를 찾아 그 순서대로 정렬해서 전송한다.
    header = rows[0]
    missing = [c for c in ('응답 일시', '이름', '연락처') if c not in header]
    if missing:
        raise ValueError(f"시트 첫 줄에 '{', '.join(missing)}' 칸이 없음")
    cols = [header.index(c) for c in ('응답 일시', '이름', '연락처')]
    filtered_rows = [[row[i] for i in cols] for row in rows]

    # 고객 이름·전화는 로그에 남기지 않는다 — 건수와 마지막 응답 시각만
    last = max((r[0] for r in filtered_rows[1:]), default="-")
    print(f"  └ 데이터 {len(filtered_rows) - 1}행, 마지막 응답 {last}")

    # 시트 제목에서 [당근광고]를 뺀 텍스트를 targetText로 사용
    payload = {
        "targetText": f['name'].replace(AD_KEYWORD, "").strip(),
        "excelData": filtered_rows,
    }
    print(f"요청 URL: {account['route']}")
    # peak-crm 은 행마다 처리해서 큰 시트를 처음 보낼 땐 몇 초 넘게 걸린다
    res = requests.post(account["route"], json=payload, timeout=30)
    print(f"요청 완료: {res.status_code} / {res.text[:500]}")
    if res.status_code != 200:
        raise RuntimeError(f"CRM 이 받지 않음 (HTTP {res.status_code})")
    try:
        result = res.json()
    except ValueError:
        result = None
    if not isinstance(result, dict) or result.get("ok") is not True:
        raise RuntimeError("CRM 응답이 예상과 다름 — 주소를 확인하세요")
    if result.get("failed"):
        raise RuntimeError(f"CRM 이 {result['failed']}행을 저장하지 못함")

def run_once() -> int:
    """한 번만 확인하고 끝낸다 (통합 실행기가 5분마다 부른다). 0 = 성공, 1 = 실패."""
    print(f"=== 데이터 확인 시작 ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===")
    return 0 if monitor_spreadsheets() else 1

# --- 주기적 모니터링 실행 영역 ---
if __name__ == "__main__":
    # --once: 한 번만 확인하고 종료
    if "--once" in sys.argv:
        sys.exit(run_once())

    INTERVAL_MINUTES = 5  # 몇 분 단위로 실행할지 설정 (예: 5분)

    print("스프레드시트 모니터링을 시작합니다.")

    # 시작 전에 모든 계정 인증을 먼저 받아둔다 (계정마다 브라우저 로그인 최초 1회)
    authenticate_all()

    while True:
        print(f"\n=== 데이터 확인 시작 ({time.strftime('%Y-%m-%d %H:%M:%S')}) ===")
        monitor_spreadsheets()
        
        print(f"\n{INTERVAL_MINUTES}분 대기 후 다시 확인합니다...")
        time.sleep(INTERVAL_MINUTES * 60)  # 초 단위로 변환하여 대기
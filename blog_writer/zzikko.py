"""찍고(zzikko) 어드민 API 클라이언트.

작업에 필요한 것(계정·비밀번호·프로필·IP)을 전부 여기서 받아 온다.
**이 프로그램은 아이디 목록을 들고 있지 않는다** — 찍고가 정본이다.

쓰는 길:
  POST /api/v1/auth/login            운영진으로 로그인 (쿠키 세션)
  GET  /api/v1/admin/blog/runner     프로필 + 계정(비밀번호 포함)
  POST /api/v1/admin/blog/login-result  로그인 결과 보고
"""
from __future__ import annotations

import time

import requests

if __package__:
    from .config import Account, Profile, Settings
else:
    from config import Account, Profile, Settings


class ZzikkoError(RuntimeError):
    pass


class Zzikko:
    def __init__(self, settings: Settings) -> None:
        self.base = f"{settings.api_base}/api/v1"
        self.settings = settings
        self.session = requests.Session()
        # 사람이 쓰는 브라우저인 척할 이유가 없다. 우리 프로그램이라고 밝힌다
        self.session.headers["User-Agent"] = "zzikko-blog-writer/0.1"

    # ------------------------------------------------------------------
    def login(self) -> None:
        res = self.session.post(
            f"{self.base}/auth/login",
            json={"email": self.settings.admin_email, "password": self.settings.admin_password},
            timeout=20,
            allow_redirects=False,
        )
        if res.status_code != 200:
            raise ZzikkoError(f"찍고 로그인 실패({res.status_code}): {self._message(res)}")
        me = res.json()
        if me.get("role") != "운영진":
            raise ZzikkoError(f"운영진 계정이 아닙니다 (지금: {me.get('role')})")

    # ------------------------------------------------------------------
    def profiles(self, only: str | None = None) -> list[Profile]:
        """돌릴 프로필과 그 안의 계정들.

        ⚠️ 응답에 **프록시 비밀번호가 들어 있다.** 로그에 찍거나 파일로 떨구지 말 것.
        """
        res = self.session.get(
            f"{self.base}/admin/blog/runner",
            params={"profile": only} if only else None,
            timeout=30,
        )
        if not res.ok:
            raise ZzikkoError(f"프로필을 받지 못했습니다({res.status_code}): {self._message(res)}")

        out: list[Profile] = []
        for row in res.json().get("items", []):
            out.append(
                Profile(
                    id=row["id"],
                    name=row["name"],
                    proxy_host=row.get("proxyHost") or "",
                    proxy_port=row.get("proxyPort"),
                    proxy_user=row.get("proxyUser") or "",
                    proxy_pass=row.get("proxyPass") or "",
                    expected_ip=row.get("expectedIp") or "",
                    vpn_location=row.get("vpnLocation") or "",
                    skin=int(row.get("skin") or 0),
                    logged_in=row.get("loggedIn"),
                    accounts=[
                        Account(
                            id=a["id"],
                            login_id=a["loginId"],
                            last_login_check_at=a.get("lastLoginCheckAt"),
                        )
                        for a in row.get("accounts", [])
                    ],
                )
            )
        return out

    # ------------------------------------------------------------------
    def pending_delete(self) -> list[tuple[int, str]]:
        """지우기로 표시해 둔 프로필들 (id, 이름)."""
        res = self.session.get(f"{self.base}/admin/blog/pending-delete", timeout=20)
        if not res.ok:
            raise ZzikkoError(f"치울 목록을 받지 못했습니다({res.status_code}): {self._message(res)}")
        return [(row["id"], row["name"]) for row in res.json().get("items", [])]

    def delete_profile(self, profile_id: int) -> None:
        """행을 지운다. **폴더를 먼저 지운 뒤에** 부를 것 — 순서가 바뀌면 폴더가 남는다."""
        res = self.session.delete(f"{self.base}/admin/blog/profiles/{profile_id}", timeout=20)
        if not res.ok:
            raise ZzikkoError(f"프로필을 지우지 못했습니다({res.status_code}): {self._message(res)}")

    # ------------------------------------------------------------------
    def record_ip(self, profile: Profile, ip: str) -> None:
        """브라우저에서 잰 IP 를 그 프로필에 적어 둔다 (찍고가 비어 있을 때만 받는다)."""
        res = self.session.post(
            f"{self.base}/admin/blog/profiles/{profile.id}/ip", json={"ip": ip}, timeout=20
        )
        if not res.ok:
            raise ZzikkoError(f"IP 를 기록하지 못했습니다({res.status_code}): {self._message(res)}")

    # ------------------------------------------------------------------
    def drafts(self) -> list[dict]:
        """원고 목록 전부 (제목·프로필·상태). **읽기만 한다** — 집어가는 건 `claim_draft` 다."""
        out: list[dict] = []
        page = 1
        while True:
            res = self.session.get(f"{self.base}/admin/blog/drafts", params={"page": page}, timeout=20)
            if not res.ok:
                raise ZzikkoError(f"원고 목록을 받지 못했습니다({res.status_code}): {self._message(res)}")
            body = res.json()
            out += body["items"]
            if page * body["size"] >= body["total"]:
                return out
            page += 1

    def claim_draft(self, profile: Profile) -> dict | None:
        res = self.session.post(
            f"{self.base}/admin/blog/runner/drafts/claim",
            json={"profileId": profile.id}, timeout=20,
        )
        if not res.ok:
            raise ZzikkoError(f"원고를 가져오지 못했습니다({res.status_code}): {self._message(res)}")
        return res.json()["item"]

    def finish_draft(self, draft: dict, ok: bool) -> None:
        res = self.session.post(
            f"{self.base}/admin/blog/runner/drafts/{draft['id']}/result",
            json={"token": draft["token"], "ok": ok}, timeout=20,
        )
        if not res.ok:
            raise ZzikkoError(f"원고 상태를 저장하지 못했습니다({res.status_code}): {self._message(res)}")

    def draft_cover(self, draft: dict) -> bytes:
        """원고의 제목 이미지(PNG). 어드민 미리보기에 뜨는 것과 **같은 그림**이다.

        그리는 건 찍고 화면 쪽이라 `/api/v1` 이 아니라 사이트 주소로 부른다.
        """
        for attempt in (1, 2, 3):
            try:
                res = self.session.get(
                    f"{self.settings.api_base}/admin/blog/drafts/{draft['id']}/cover.png", timeout=30
                )
                if res.ok and res.content.startswith(b"\x89PNG"):
                    return res.content
                reason = str(res.status_code)
            except requests.RequestException as error:
                reason = type(error).__name__
            if attempt < 3:
                time.sleep(2)
        raise ZzikkoError(f"원고의 제목 이미지를 받지 못했습니다({reason})")

    def unapprove_draft(self, draft: dict) -> None:
        """'작성 대기' 를 '승인 대기' 로 거둔다. 사람이 다시 승인하기 전에는 안 내려온다."""
        res = self.session.patch(
            f"{self.base}/admin/blog/drafts/{draft['id']}/approval", json={"approved": False}, timeout=20
        )
        if not res.ok:
            raise ZzikkoError(f"원고를 승인 대기로 돌리지 못했습니다({res.status_code}): {self._message(res)}")

    def need_login(self, profile: Profile) -> None:
        """로그인이 풀려 있다고 알린다 (어드민의 '로그인 상태' 가 '필요' 가 된다).

        ⚠️ `report_login(ok=False)` 로 알리지 않는다. 그건 계정을 '쓸 수 없음' 으로 내려서
        다음부터 아예 안 돈다.
        """
        res = self.session.patch(
            f"{self.base}/admin/blog/profiles/{profile.id}/login", json={"loggedIn": False}, timeout=20
        )
        if not res.ok:
            raise ZzikkoError(f"로그인 상태를 적지 못했습니다({res.status_code}): {self._message(res)}")

    def report_login(self, account: Account, ok: bool, profile: str | None = None) -> None:
        """로그인 결과를 알린다. 실패로 보고하면 그 계정이 '쓸 수 없음'으로 내려간다."""
        body: dict[str, object] = {"accountId": account.id, "ok": ok}
        if ok and profile:
            body["profile"] = profile
        res = self.session.post(f"{self.base}/admin/blog/login-result", json=body, timeout=20)
        if not res.ok:
            raise ZzikkoError(f"결과를 보고하지 못했습니다({res.status_code}): {self._message(res)}")

    # ------------------------------------------------------------------
    @staticmethod
    def _message(res: "requests.Response") -> str:
        try:
            return str(res.json().get("message", res.text[:200]))
        except Exception:
            return res.text[:200]

"""Standalone rank worker settings and admin session."""
from dataclasses import dataclass, field
import json
import sys
from pathlib import Path
import requests


@dataclass(frozen=True)
class Settings:
    api_base: str
    admin_email: str
    admin_password: str = field(repr=False)

    @classmethod
    def load(cls):
        entry = Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__)
        path = entry.with_name("settings.json")
        if not path.is_file():
            raise ValueError(f"실행 파일과 같은 폴더에 settings.json을 넣어 주세요. ({path})")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        for name in ("api_base", "admin_email", "admin_password"):
            if not isinstance(data.get(name), str) or not data[name].strip():
                raise ValueError(f"settings.json에서 {name} 항목을 확인하세요.")
        return cls(data["api_base"].strip().rstrip("/"), data["admin_email"].strip(), data["admin_password"])


class ZzikkoError(RuntimeError):
    pass


class ServerBusy(ZzikkoError):
    """서버 재시작·배포처럼 기다리면 풀리는 오류. 같은 요청을 다시 보낸다."""


def raise_if_busy(response):
    if response.status_code >= 500 or response.status_code in (408, 429):
        raise ServerBusy(f"서버 일시 오류 ({response.status_code})")


class Zzikko:
    def __init__(self, settings):
        self.settings = settings
        self.session = requests.Session()
        self.session.headers["User-Agent"] = "zzikko-rank/1.0"

    def login(self):
        s = self.settings
        response = self.session.post(
            s.api_base + "/api/v1/auth/login",
            json={"email": s.admin_email, "password": s.admin_password},
            timeout=20, allow_redirects=False,
        )
        raise_if_busy(response)
        if response.status_code != 200:
            raise ZzikkoError(f"찍고 로그인 실패 ({response.status_code})")
        if response.json().get("role") != "운영진" or not self.session.cookies.get("zzikko_session"):
            raise ZzikkoError("운영진 권한 또는 로그인 세션을 확인하세요.")

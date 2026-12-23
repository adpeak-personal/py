"""Compatibility types for callers shared with n_rank."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    api_base: str
    admin_email: str
    admin_password: str = field(repr=False)

    @classmethod
    def load(cls):
        return cls("", "", "")


class ZzikkoError(RuntimeError):
    pass


class Zzikko:
    def __init__(self, settings):
        self.settings = settings
        self.session = None

    def login(self):
        raise ZzikkoError("n_test에서는 관리 서버에 연결할 수 없습니다.")

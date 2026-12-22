"""VPN 자리 바꾸기.

VPN 프로그램마다 명령이 다르므로, **명령 틀은 `settings.json` 에 둔다.**
찍고에는 자리 이름(`vpnLocation`)만 저장한다.

    "vpn_command": "nordvpn.exe -c -n \\"{location}\\"",
    "vpn_wait_seconds": 8

⚠️ **명령을 찍고(서버)에 저장하지 않는 이유**: 서버가 내려준 문자열을 이 PC 에서
   그대로 실행하게 되면, 어드민 계정이 하나 뚫렸을 때 사무실 PC 에서 아무 명령이나
   돌릴 수 있는 길이 된다. 서버는 **자리 이름이라는 데이터만** 주고, 무엇을 실행할지는
   이 PC 의 설정 파일이 정한다.

`vpn_command`가 비어 있으면 보나IP를 사용한다.
"""
from __future__ import annotations

import subprocess
import time

from config import Profile, Settings


def switch_vpn(profile: Profile, settings: Settings, log=print, stopped=lambda: False) -> bool:
    """이 프로필 자리로 VPN 을 옮긴다. 자동 전환을 안 쓰면 False.

    순서가 셋이다.
      1. `vpn_command` 가 있으면 그걸 돌린다 (업체가 CLI 를 주는 경우)
      2. 없으면 보나IP에 로그인하고 프로필 IP로 전환한다 (일반 권한에서는 사람을 기다린다)
      3. 그것도 없으면 아무것도 안 한다 (부르는 쪽이 사람에게 묻는다)
    """
    if not settings.vpn_command:
        return _switch_bona(profile, log, stopped)
    if not profile.vpn_location:
        print(f"  [{profile.name}] VPN 위치 이름이 비어 있어 자동 전환을 건너뜁니다")
        return False

    command = settings.vpn_command.replace("{location}", profile.vpn_location)
    print(f"  VPN 전환: {profile.vpn_location}")
    try:
        result = subprocess.run(command, shell=True, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        print("  VPN 전환 명령이 끝나지 않았습니다 (120초)")
        return False

    if result.returncode != 0:
        out = (result.stderr or result.stdout or "").strip()[:200]
        print(f"  VPN 전환 실패 (코드 {result.returncode}): {out}")
        return False

    # 연결이 실제로 붙을 때까지 잠깐 기다린다. 명령이 끝나도 터널은 아직인 경우가 많다
    time.sleep(settings.vpn_wait_seconds)
    return True


class VpnError(RuntimeError):
    """이 프로필을 지금 IP 로 돌리면 안 된다."""


#: 보나IP 에서 나온 뒤 원래 회선으로 돌아올 때까지 기다리는 시간(초)
LINE_WAIT = 30.0


def _back_to_line(target: str, bona, log, stopped) -> bool:
    """보나IP 에서 나와 **이 PC 의 원래 회선**으로 돌아간다."""
    log(f"  {target} 은 보나IP 목록에 없습니다. 로그아웃하고 원래 회선으로 돌아갑니다")
    if not bona.logout(log):
        raise VpnError("보나IP 에서 로그아웃하지 못했습니다")
    seen = None
    deadline = time.monotonic() + LINE_WAIT
    while not stopped():
        # 나온 직후에는 연결이 잠깐 끊겨 못 재거나 옛 IP 가 보인다
        seen = bona.public_ip() or seen
        if seen == target:
            log(f"  원래 회선으로 돌아왔습니다: {target}")
            return True
        if time.monotonic() >= deadline:
            raise VpnError(f"원래 회선의 IP 는 {seen or '알 수 없음'} 이고 이 프로필은 {target} 입니다")
        time.sleep(1.0)
    return False


def _switch_bona(profile: Profile, log=print, stopped=lambda: False) -> bool:
    """보나IP 에 로그인하고, 붙은 IP 가 이 프로필 것이 아니면 바꾼다."""
    try:
        import bona
    except Exception:
        return False
    if not bona.is_running():
        return False
    target = profile.expected_ip
    # 로그인 전에 이미 맞으면(사무실 회선을 그대로 쓰는 프로필) 로그인하지 않는다.
    # 로그인하면 고정 IP 가 붙어 오히려 어긋난다
    if target and bona.public_ip() == target:
        log(f"  이미 {target} 입니다")
        return True
    if not bona.ensure_login(log, stopped):
        # ⚠️ 여기서 그냥 지나가면 IP 가 빈 프로필에 **이 PC 의 원래 IP** 가 적히고
        # 그 IP 로 네이버에 로그인한다
        raise VpnError("보나IP 에 로그인하지 못했습니다")
    if not target:
        return True  # 로그인해서 붙은 IP 를 이 프로필 것으로 적게 된다
    if bona.public_ip() == target:
        log(f"  이미 {target} 입니다")
        return True
    if not bona.is_admin():
        return bona.wait_until_ip(target, log)

    # 앞 프로필 때문에 로그인돼 있는데 이번 것은 원래 회선을 쓰는 경우다.
    # ⚠️ 목록을 **온전히 읽었을 때만** 없다고 본다. 덜 읽힌 것을 없다고 보면 멀쩡한 연결을 끊는다
    addresses = [ip for ip, _ in bona.list_ips(log)]
    if addresses and all(addresses) and target not in addresses:
        return _back_to_line(target, bona, log, stopped)

    from switch_bona_ip import switch_assigned_ip

    try:
        log(f"  보나IP 자동 전환: {target}")
        log(switch_assigned_ip(target))
    except Exception as error:
        log(f"  보나IP 자동 전환 실패: {error}")
        return False
    return bona.wait_until_ip(target, log, timeout=30, quiet=True)

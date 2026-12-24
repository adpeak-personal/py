"""Optional USB tethering checks for Windows. No credentials or IPs persisted."""
from ipaddress import IPv4Address
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import requests


def command(*args):
    try:
        r = subprocess.run(args, capture_output=True, timeout=12, creationflags=subprocess.CREATE_NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise RuntimeError("ADB 또는 네트워크 확인 실패. USB 연결을 확인하세요.") from e
    if r.returncode:
        raise RuntimeError("명령 실행 실패. USB 디버깅 승인과 기기 권한을 확인하세요.")
    return r.stdout.decode("utf8", "replace").strip()


def check_route():
    script = r"""
    $ErrorActionPreference='Stop'
    $routes=@(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' |
      Where-Object {$_.State -ne 'Unreachable'} | Select-Object -ExpandProperty InterfaceIndex -Unique)
    if($routes.Count -ne 1){'other';exit}
    $a=Get-NetAdapter -InterfaceIndex $routes[0]
    if($a.Status -eq 'Up' -and $a.PnPDeviceID -like 'USB\VID_04E8*'){'samsung'}
    elseif($a.Status -eq 'Up' -and $a.PnPDeviceID -like 'USB\*' -and $a.InterfaceDescription -match 'RNDIS|Remote NDIS|Mobile USB|NCM'){ 'usb' }
    """
    if command("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script) not in ("samsung", "usb"):
        raise RuntimeError("갤럭시 USB 테더링을 켜고 다른 인터넷 연결을 해제하세요.")


def public_ip():
    with requests.Session() as session:
        session.trust_env = False
        response = session.get("https://api.ipify.org", timeout=5, allow_redirects=False)
        response.raise_for_status()
        return IPv4Address(response.text.strip())


class Tether:
    def __init__(self, say, stop):
        self.say, self.stop = say, stop
        entry = Path(sys.executable) if getattr(sys, "frozen", False) else Path(__file__)
        portable_adb = entry.parent / "platform-tools" / "adb.exe"
        self.adb = str(portable_adb) if portable_adb.is_file() else shutil.which("adb")
        if not self.adb:
            raise RuntimeError("ADB를 찾을 수 없습니다. platform-tools 설치를 확인하세요.")
        devices = [s.split() for s in command(self.adb, "devices", "-l").splitlines()
                   if s.strip() and not s.startswith(("List of", "*"))]
        if len(devices) != 1 or devices[0][1:2] != ["device"] or not re.fullmatch(r"[A-Za-z0-9_-]+", devices[0][0]):
            raise RuntimeError("USB로 갤럭시 한 대만 연결하고 휴대폰에서 USB 디버깅을 승인하세요.")
        self.serial = devices[0][0]
        if self.shell("getprop", "ro.product.manufacturer").lower() != "samsung":
            raise RuntimeError("연결된 기기가 갤럭시인지 확인하세요.")
        self.ready()
        say("갤럭시 ADB 및 USB 테더링 확인 완료")

    def shell(self, *args):
        return command(self.adb, "-s", self.serial, "shell", *args)

    def ready(self):
        if self.shell("settings", "get", "global", "airplane_mode_on") != "0":
            raise RuntimeError("휴대폰 비행기 모드를 먼저 꺼 주세요.")
        if not re.search(r"\b(rndis|ncm)\b", self.shell("getprop", "sys.usb.state"), re.I):
            raise RuntimeError("휴대폰의 USB 테더링이 꺼져 있습니다.")
        check_route()

    def cycle(self):
        try:
            self.shell("cmd", "connectivity", "airplane-mode", "enable")
            time.sleep(1)
            if self.shell("settings", "get", "global", "airplane_mode_on") != "1":
                raise RuntimeError("이 기기에서 비행기 모드 전환이 허용되지 않았습니다.")
            self.stop.wait(3)
        finally:
            for _ in range(3):
                try:
                    self.shell("cmd", "connectivity", "airplane-mode", "disable")
                    time.sleep(1)
                    if self.shell("settings", "get", "global", "airplane_mode_on") == "0":
                        break
                except RuntimeError:
                    time.sleep(1)
            else:
                raise RuntimeError("비행기 모드 복구 실패! 휴대폰에서 직접 꺼 주세요.")

    def renew(self):
        self.ready()
        try:
            before = public_ip()
        except (requests.RequestException, ValueError) as e:
            raise RuntimeError("기존 공인 IP 확인 실패. 연결 상태를 확인하세요.") from e
        for attempt in range(2):
            if self.stop.is_set():
                raise RuntimeError("중지 요청")
            self.ready()
            self.say(f"휴대폰 데이터 재연결 중 ({attempt+1}/2)")
            self.cycle()
            deadline = time.monotonic()+40
            while time.monotonic()<deadline:
                if self.stop.wait(2):
                    raise RuntimeError("중지 요청")
                try:
                    self.ready()
                    after = public_ip()
                except (RuntimeError, requests.RequestException, ValueError):
                    continue
                if before != after:
                    self.say("USB 테더링 복구 및 공인 IP 변경 확인")
                    return
                self.say("공인 IP가 동일합니다.")
                break
            else:
                raise RuntimeError("USB 테더링 복구 시간 초과. 휴대폰 연결을 확인하세요.")
        raise RuntimeError("두 번 재연결 후에도 IP가 같아 중지했습니다.")

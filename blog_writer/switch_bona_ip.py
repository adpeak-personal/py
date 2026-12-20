"""Switch to an assigned IP in the open BonaIP client."""

import argparse
import ctypes
from ipaddress import IPv4Address
import sys
import time


def find_ip_row(ip_list, target):
    addresses = [
        ip_list.get_item(index).text().strip()
        for index in range(ip_list.item_count())
    ]
    rows = [index for index, address in enumerate(addresses) if address == target]
    if len(rows) != 1:
        readable_count = sum(bool(address) for address in addresses)
        raise RuntimeError(
            f"보나IP 목록에서 {target} 행을 하나로 식별할 수 없습니다. "
            f"감지한 행 {len(addresses)}개, IP 열을 읽은 행 {readable_count}개, "
            f"일치한 행 {len(rows)}개."
        )
    return rows[0]


def switch_ip(window, target):
    ip_list = window.child_window(class_name="SysListView32").wrapper_object()
    row = find_ip_row(ip_list, target)
    if ip_list.get_item(row, 3).text().strip() == "사용":
        return f"{target}는 이미 사용 중입니다."

    controls = [
        control for control in window.descendants()
        if control.is_visible() and control.window_text().strip() == "IP변경"
    ]
    if len(controls) != 1:
        raise RuntimeError("보나IP의 IP변경 버튼을 식별할 수 없습니다.")
    button = controls[0]
    if not button.is_enabled():
        raise RuntimeError("보나IP의 IP변경 버튼이 비활성 상태입니다.")

    items = [ip_list.get_item(index) for index in range(ip_list.item_count())]
    for index, item in enumerate(items):
        if index != row and item.is_checked():
            item.uncheck()
    if not items[row].is_checked():
        items[row].check()

    checked_ips = [
        item.text().strip() for item in items if item.is_checked()
    ]
    if checked_ips != [target]:
        raise RuntimeError("목표 IP 한 개만 선택된 상태를 확인할 수 없습니다.")
    button.click_input()

    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        row = find_ip_row(ip_list, target)
        if ip_list.get_item(row, 3).text().strip() == "사용":
            return f"전환 완료: {target}"
        time.sleep(0.5)
    raise RuntimeError(f"30초 안에 {target}의 사용 상태를 확인하지 못했습니다.")


def switch_assigned_ip(target):
    from pywinauto import Desktop

    import bona

    hwnd = bona.find_window()
    if hwnd is None:
        raise RuntimeError("보나IP 에 로그인돼 있지 않습니다.")
    window = Desktop(backend="win32").window(handle=hwnd)
    window.wait("ready", timeout=5)
    if window.is_minimized():
        window.restore()
    return switch_ip(window, str(IPv4Address(target)))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", type=IPv4Address, help="전환할 보나IP 주소")
    args = parser.parse_args()

    if sys.platform != "win32":
        parser.exit(1, "이 스크립트는 Windows에서 실행해야 합니다.\n")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        parser.exit(
            1,
            "현재 터미널에 관리자 권한이 없습니다. "
            "PowerShell 또는 명령 프롬프트를 '관리자 권한으로 실행'한 뒤 다시 실행해 주세요.\n",
        )

    try:
        print(switch_assigned_ip(args.ip))
    except ImportError:
        print("pywinauto 패키지를 설치해 주세요. python -m pip install pywinauto", file=sys.stderr)
        return 1
    except Exception as exc:
        print(f"전환 실패: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

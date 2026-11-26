"""시험용 글감 — 제목·본문과 **그림 파일 두 장**.

진짜 글감은 나중에 찍고(또는 작성기)에서 받아 올 자리다. 지금은 길이 뚫렸는지만
보려는 것이므로, 아무 글과 아무 그림을 여기서 만들어 쓴다.

그림은 밖에서 받아오지 않고 **직접 만든다** — 받아온 파일은 무엇이 들었는지 모르고,
인터넷이 막힌 자리에서도 시험은 돌아야 한다. PNG 를 손으로 짜는 건 `zlib` 만으로
된다(파이썬에 들어 있다).
"""
from __future__ import annotations

import struct
import time
import zlib
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
# 시험용 그림이 쌓이는 곳 (git 에 올리지 않는다)
TEST_IMG_DIR = BASE_DIR / "test_img"

TITLE = "테스트 글 — 지우셔도 됩니다"
BLOCKS: list[tuple[str, str]] = [
    ("text", "첫 번째 문단입니다. 길이 제대로 뚫렸는지 보려고 쓰는 글입니다."),
    ("image", "01"),
    ("text", "두 번째 문단입니다. 사진 한 장이 위에 들어갔어야 맞습니다."),
    ("image", "02"),
    ("text", "마지막 문단입니다. 여기까지 보이면 글쓰기까지는 다 된 것입니다."),
]


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def make_png(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> Path:
    """줄무늬가 있는 단색 PNG 한 장. 두 장을 눈으로 구분하려고 무늬를 넣는다."""
    red, green, blue = rgb
    rows = bytearray()
    for y in range(height):
        rows.append(0)  # 줄마다 앞에 붙는 필터 종류 (0 = 없음)
        dim = 0 if (y // 24) % 2 == 0 else 40  # 24픽셀마다 조금 어둡게
        for _ in range(width):
            rows += bytes((max(red - dim, 0), max(green - dim, 0), max(blue - dim, 0)))

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)  # 8비트 트루컬러
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", head)
        + _chunk(b"IDAT", zlib.compress(bytes(rows), 6))
        + _chunk(b"IEND", b"")
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return path


def test_images() -> dict[str, Path]:
    """시험용 그림을 만들어(없으면) 이름 → 경로로 돌려준다."""
    stamp = time.strftime("%m%d")
    made = {}
    for name, rgb in (("01", (80, 140, 220)), ("02", (220, 140, 80))):
        path = TEST_IMG_DIR / f"test-{stamp}-{name}.png"
        if not path.exists():
            make_png(path, 800, 450, rgb)
        made[name] = path
    return made


if __name__ == "__main__":
    for name, path in test_images().items():
        print(f"{name}: {path} ({path.stat().st_size:,} 바이트)")

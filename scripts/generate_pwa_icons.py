#!/usr/bin/env python3
"""
scripts/generate_pwa_icons.py

Generates crisp 4x-supersampled RGBA PNG icons for PWA & Google Play Store TWA
(`any` and padded `maskable` variants in 192x192 and 512x512) using Python stdlib only.
"""

from __future__ import annotations

import math
import struct
import zlib
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
ICONS_DIR = ROOT_DIR / "daily-close-pwa" / "public" / "icons"

BG_COLOR = (11, 107, 87, 255)    # #0b6b57
WHITE = (255, 255, 255, 255)
GOLD = (244, 185, 66, 255)       # #f4b942
TRANSPARENT = (0, 0, 0, 0)


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(tag + data) & 0xFFFFFFFF
    return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)


def _write_png(path: Path, size: int, rows: bytearray) -> None:
    stride = 1 + size * 4
    raw = bytearray(stride * size)
    for y in range(size):
        src_off = y * size * 4
        dst_off = y * stride
        raw[dst_off] = 0
        raw[dst_off + 1 : dst_off + stride] = rows[src_off : src_off + size * 4]

    ihdr = struct.pack("!IIBBBBB", size, size, 8, 6, 0, 0, 0)
    compressed = zlib.compress(bytes(raw), level=9)
    png = b"".join([
        b"\x89PNG\r\n\x1a\n",
        _png_chunk(b"IHDR", ihdr),
        _png_chunk(b"IDAT", compressed),
        _png_chunk(b"IEND", b""),
    ])
    path.write_bytes(png)


def _dist_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    vx, vy = bx - ax, by - ay
    wx, wy = px - ax, py - ay
    len_sq = vx * vx + vy * vy
    t = 0.0 if len_sq == 0.0 else max(0.0, min(1.0, (wx * vx + wy * vy) / len_sq))
    dx = px - (ax + t * vx)
    dy = py - (ay + t * vy)
    return math.hypot(dx, dy)


def _inside_rounded_square(u: float, v: float, radius: float) -> bool:
    dx = max(0.0, abs(u - 256.0) - (256.0 - radius))
    dy = max(0.0, abs(v - 256.0) - (256.0 - radius))
    return (dx * dx + dy * dy) <= (radius * radius)


def _sample_icon(u: float, v: float, maskable: bool) -> tuple[int, int, int, int]:
    """Sample normalized 512x512 icon coordinates."""
    if maskable:
        # Adaptive icons safe zone is ~72% centered circle; scale artwork 0.72x centered at (256, 256)
        su = 256.0 + (u - 256.0) / 0.72
        sv = 256.0 + (v - 256.0) / 0.72
        in_bg = True
    else:
        su, sv = u, v
        in_bg = _inside_rounded_square(u, v, 120.0)

    if not in_bg:
        return TRANSPARENT

    # Gold badge + emerald checkmark
    dc = math.hypot(su - 365.0, sv - 342.0)
    if dc <= 58.0:
        d_chk1 = _dist_segment(su, sv, 338.0, 342.0, 356.0, 360.0)
        d_chk2 = _dist_segment(su, sv, 356.0, 360.0, 394.0, 318.0)
        if min(d_chk1, d_chk2) <= 9.0:
            return BG_COLOR
        return GOLD

    # Three ledger bars matching icon.svg
    if 120.0 <= su <= 392.0 and 164.0 <= sv <= 216.0:
        return WHITE
    if 120.0 <= su <= 316.0 and 250.0 <= sv <= 302.0:
        return WHITE
    if 120.0 <= su <= 256.0 and 336.0 <= sv <= 388.0:
        return WHITE

    return BG_COLOR


def render_icon(out_path: Path, size: int, maskable: bool) -> None:
    ss = 4
    scale = 512.0 / size
    offsets = [(i + 0.5) / ss for i in range(ss)]
    samples_count = ss * ss
    buf = bytearray(size * size * 4)

    for y in range(size):
        for x in range(size):
            r_sum = g_sum = b_sum = a_sum = 0
            for oy in offsets:
                v = (y + oy) * scale
                for ox in offsets:
                    u = (x + ox) * scale
                    r, g, b, a = _sample_icon(u, v, maskable=maskable)
                    r_sum += r * a
                    g_sum += g * a
                    b_sum += b * a
                    a_sum += a
            idx = (y * size + x) * 4
            if a_sum == 0:
                buf[idx : idx + 4] = b"\x00\x00\x00\x00"
            else:
                buf[idx] = round(r_sum / a_sum)
                buf[idx + 1] = round(g_sum / a_sum)
                buf[idx + 2] = round(b_sum / a_sum)
                buf[idx + 3] = round(a_sum / samples_count)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    _write_png(out_path, size, buf)
    print(f"Generated {out_path} ({out_path.stat().st_size} bytes)")


def main() -> None:
    render_icon(ICONS_DIR / "icon-192.png", 192, maskable=False)
    render_icon(ICONS_DIR / "icon-512.png", 512, maskable=False)
    render_icon(ICONS_DIR / "icon-maskable-192.png", 192, maskable=True)
    render_icon(ICONS_DIR / "icon-maskable-512.png", 512, maskable=True)


if __name__ == "__main__":
    main()

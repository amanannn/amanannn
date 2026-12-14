#!/usr/bin/env python3
"""Generate high-res colored Dark & Light ASCII art JSON from assets/avatar.jpg."""

from __future__ import annotations

import json
from collections import deque
from pathlib import Path
from PIL import Image, ImageEnhance, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
AVATAR_PATH = ROOT / "assets" / "avatar.jpg"
DARK_OUT = ROOT / "assets" / "ascii_dark.json"
LIGHT_OUT = ROOT / "assets" / "ascii_light.json"

COLS = 96
CHAR_ASPECT = 0.54  # monospace char advance / SVG line-height

# Ligature-free alphanumeric density ramp (dense -> sparse)
DENSE_TO_SPARSE = "@#WM8B0QOZmwqpdbkhao*cvunxrjft;:,"


def build_alpha_mask(rgb_img: Image.Image, threshold: int = 242) -> Image.Image:
    """Compute clean foreground alpha mask at full resolution, removing outer white bg & top hairpin holes."""
    w, h = rgb_img.size
    px = rgb_img.load()
    is_bg = [[False] * w for _ in range(h)]

    def near_white(x: int, y: int) -> bool:
        r, g, b = px[x, y]
        return r >= threshold and g >= threshold and b >= threshold

    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        for y in (0, h - 1):
            if near_white(x, y) and not is_bg[y][x]:
                is_bg[y][x] = True
                q.append((x, y))
    for y in range(h):
        for x in (0, w - 1):
            if near_white(x, y) and not is_bg[y][x]:
                is_bg[y][x] = True
                q.append((x, y))

    while q:
        cx, cy = q.popleft()
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h and not is_bg[ny][nx] and near_white(nx, ny):
                is_bg[ny][nx] = True
                q.append((nx, ny))

    # Also clear enclosed pure-white gaps inside hairpins / hair crossing in top 35%
    top_limit = int(h * 0.35)
    for y in range(top_limit):
        for x in range(w):
            if not is_bg[y][x]:
                r, g, b = px[x, y]
                if r >= 250 and g >= 250 and b >= 250:
                    is_bg[y][x] = True

    alpha_img = Image.new("L", (w, h), 255)
    apx = alpha_img.load()
    for y in range(h):
        for x in range(w):
            if is_bg[y][x]:
                apx[x, y] = 0
    return alpha_img


def luma(r: int, g: int, b: int) -> float:
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def unpremultiply_white(r: int, g: int, b: int, alpha_norm: float) -> tuple[int, int, int]:
    """Strip blended white background from semi-transparent silhouette edge cells."""
    if alpha_norm >= 0.99:
        return r, g, b
    inv = 1.0 - alpha_norm
    ur = max(0, min(255, round((r - inv * 255.0) / alpha_norm)))
    ug = max(0, min(255, round((g - inv * 255.0) / alpha_norm)))
    ub = max(0, min(255, round((b - inv * 255.0) / alpha_norm)))
    return ur, ug, ub


def adjust_color_dark(r: int, g: int, b: int) -> tuple[int, int, int]:
    """Lift very dark lineart/sleeves so they remain crisp on #161b22."""
    y = luma(r, g, b)
    if y < 74.0:
        lift = 74.0 - y
        r = min(255, int(r + lift * 0.92))
        g = min(255, int(g + lift * 0.95))
        b = min(255, int(b + lift * 1.02))
    return r, g, b


def adjust_color_light(r: int, g: int, b: int) -> tuple[int, int, int]:
    """Deepen very bright shirt/skin highlights so they read crisply on #ffffff."""
    y = luma(r, g, b)
    if y > 202.0:
        scale = 202.0 / y
        r = max(0, int(r * scale))
        g = max(0, int(g * scale))
        b = max(0, int(b * scale))
    return r, g, b


def quantize_hex(r: int, g: int, b: int, step: int = 16) -> str:
    qr = min(255, max(0, (r // step) * step + step // 2))
    qg = min(255, max(0, (g // step) * step + step // 2))
    qb = min(255, max(0, (b // step) * step + step // 2))
    return f"#{qr:02x}{qg:02x}{qb:02x}"


def merge_runs(cells: list[tuple[str, str]]) -> list[list[str]]:
    """Merge consecutive (hex_color, char) cells with the same color; strip trailing bg."""
    while cells and cells[-1][0] == "":
        cells.pop()
    if not cells:
        return []
    runs: list[list[str]] = []
    cur_color, cur_chars = cells[0][0], [cells[0][1]]
    for color, ch in cells[1:]:
        if color == cur_color:
            cur_chars.append(ch)
        else:
            runs.append([cur_color, "".join(cur_chars)])
            cur_color, cur_chars = color, [ch]
    runs.append([cur_color, "".join(cur_chars)])
    return runs


def generate_colored_ascii(
    img_path: Path = AVATAR_PATH,
    cols: int = COLS,
    char_aspect: float = CHAR_ASPECT,
) -> tuple[dict, dict]:
    with Image.open(img_path) as raw:
        rgb = raw.convert("RGB")

    w, h = rgb.size
    rows = max(1, round(cols * (h / w) * char_aspect))

    alpha_hi = build_alpha_mask(rgb, threshold=242)
    small_alpha = alpha_hi.resize((cols, rows), Image.Resampling.LANCZOS).load()

    dark_src = ImageEnhance.Color(rgb).enhance(1.15).resize((cols, rows), Image.Resampling.LANCZOS).load()
    light_src = ImageEnhance.Color(rgb).enhance(1.18).resize((cols, rows), Image.Resampling.LANCZOS).load()

    gray = rgb.convert("L")
    gray = ImageEnhance.Contrast(gray).enhance(1.25)
    line_hi = Image.blend(gray, gray.filter(ImageFilter.MinFilter(size=3)), alpha=0.40)
    small_line = line_hi.resize((cols, rows), Image.Resampling.LANCZOS).load()

    dark_rows: list[list[list[str]]] = []
    light_rows: list[list[list[str]]] = []

    ramp_len = len(DENSE_TO_SPARSE)
    for y in range(rows):
        d_cells: list[tuple[str, str]] = []
        l_cells: list[tuple[str, str]] = []
        for x in range(cols):
            alpha_norm = small_alpha[x, y] / 255.0
            lum_norm = small_line[x, y] / 255.0

            # Light mode
            if alpha_norm < 0.45:
                l_cells.append(("", " "))
            else:
                lr, lg, lb = unpremultiply_white(*light_src[x, y], alpha_norm)
                lr, lg, lb = adjust_color_light(lr, lg, lb)
                l_idx = min(ramp_len - 1, max(0, round((lum_norm**0.95) * (ramp_len - 1))))
                l_cells.append((quantize_hex(lr, lg, lb), DENSE_TO_SPARSE[l_idx]))

            # Dark mode (stricter alpha threshold to eliminate white halo)
            if alpha_norm < 0.65:
                d_cells.append(("", " "))
            else:
                dr, dg, db = unpremultiply_white(*dark_src[x, y], alpha_norm)
                dr, dg, db = adjust_color_dark(dr, dg, db)
                d_pos = 0.08 + 0.58 * (1.0 - lum_norm * 0.65)
                d_idx = min(ramp_len - 1, max(0, round((1.0 - d_pos) * (ramp_len - 1))))
                d_cells.append((quantize_hex(dr, dg, db), DENSE_TO_SPARSE[d_idx]))

        dark_rows.append(merge_runs(d_cells))
        light_rows.append(merge_runs(l_cells))

    dark_data = {"cols": cols, "rows": rows, "lines": dark_rows}
    light_data = {"cols": cols, "rows": rows, "lines": light_rows}
    return dark_data, light_data


def main() -> None:
    dark_data, light_data = generate_colored_ascii()
    DARK_OUT.write_text(json.dumps(dark_data, separators=(",", ":")), encoding="utf-8")
    LIGHT_OUT.write_text(json.dumps(light_data, separators=(",", ":")), encoding="utf-8")
    print(
        f"Generated {DARK_OUT.name} ({DARK_OUT.stat().st_size // 1024} KB) and "
        f"{LIGHT_OUT.name} ({LIGHT_OUT.stat().st_size // 1024} KB) "
        f"[{dark_data['cols']}x{dark_data['rows']}]"
    )


if __name__ == "__main__":
    main()

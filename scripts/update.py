#!/usr/bin/env python3
"""Fetch GitHub stats and render dual-mode Tokyo Night Neofetch SVGs."""

from __future__ import annotations

import calendar
import datetime
import html
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "assets"
DARK_ASCII_PATH = ASSETS_DIR / "ascii_dark.json"
LIGHT_ASCII_PATH = ASSETS_DIR / "ascii_light.json"
DARK_SVG_PATH = ROOT / "dark_mode.svg"
LIGHT_SVG_PATH = ROOT / "light_mode.svg"

GH_USER = os.environ.get("GH_USER", "amanannn")
CODING_START = datetime.date(2025, 8, 1)

LINE_WIDTH = 68
COL_WIDTH = 32
COL_GAP = 4  # 32 + 4 + 32 = 68

FONT_FAMILY = (
    "'JetBrains Mono', 'JetBrainsMono Nerd Font Mono', 'Fira Code', "
    "'SFMono-Regular', Consolas, 'DejaVu Sans Mono', monospace"
)

THEMES = {
    "dark": {
        "outer_bg": "#0d1117",
        "bg": "#161b22",
        "border": "#21262d",
        "title_bar": "#565f89",
        "user": "#7aa2f7",
        "at": "#565f89",
        "host": "#bb9af7",
        "rule": "#3b4261",
        "key": "#7aa2f7",
        "dots": "#3b4261",
        "value": "#c0caf5",
        "section": "#bb9af7",
        "stat_num": "#9ece6a",
        "swatches": [
            "#414868",
            "#f7768e",
            "#9ece6a",
            "#e0af68",
            "#7aa2f7",
            "#bb9af7",
            "#7dcfff",
            "#c0caf5",
        ],
    },
    "light": {
        "outer_bg": "",
        "bg": "#ffffff",
        "border": "#d0d7de",
        "title_bar": "#6e7781",
        "user": "#2e7de9",
        "at": "#8990b3",
        "host": "#8250df",
        "rule": "#d0d7de",
        "key": "#2e7de9",
        "dots": "#b6c2cf",
        "value": "#24292f",
        "section": "#8250df",
        "stat_num": "#1a7f37",
        "swatches": [
            "#24292f",
            "#cf222e",
            "#1a7f37",
            "#9a6700",
            "#0969da",
            "#8250df",
            "#1b7c83",
            "#6e7781",
        ],
    },
}

SEED_STATS = {
    "contributions": 445,
    "commits": 426,
    "repos": 17,
    "stars": 22,
    "followers": 4,
    "since": "2025",
}


def _post_graphql(token: str, user: str, query: str, variables: dict) -> dict | None:
    payload = json.dumps({"query": query, "variables": variables}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        headers={
            "Authorization": f"bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": f"{user}-profile-updater",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None


def graphql_query(token: str, user: str) -> dict | None:
    profile_query = """
    query($login: String!) {
      user(login: $login) {
        createdAt
        repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
          totalCount
          nodes { stargazerCount }
        }
        followers { totalCount }
      }
    }
    """
    body = _post_graphql(token, user, profile_query, {"login": user})
    u = ((body or {}).get("data") or {}).get("user")
    if not u:
        return None

    created_year = int(u["createdAt"][:4])
    current_year = datetime.date.today().year
    year_blocks = "\n".join(
        f'        y{yr}: contributionsCollection(from: "{yr}-01-01T00:00:00Z", to: "{yr}-12-31T23:59:59Z") {{\n'
        f"          restrictedContributionsCount\n"
        f"          totalCommitContributions\n"
        f"          contributionCalendar {{ totalContributions }}\n"
        f"        }}"
        for yr in range(created_year, current_year + 1)
    )
    contrib_query = f"""
    query($login: String!) {{
      user(login: $login) {{
{year_blocks}
      }}
    }}
    """
    c_body = _post_graphql(token, user, contrib_query, {"login": user})
    cu = ((c_body or {}).get("data") or {}).get("user")
    if not cu:
        return None

    total_contributions = 0
    total_commits = 0
    total_restricted = 0
    for yr in range(created_year, current_year + 1):
        col = cu.get(f"y{yr}") or {}
        cal = (col.get("contributionCalendar") or {}).get("totalContributions", 0)
        pub_commits = col.get("totalCommitContributions", 0)
        restricted = col.get("restrictedContributionsCount", 0)
        total_contributions += cal
        total_commits += pub_commits + restricted
        total_restricted += restricted

    repos = u["repositories"]
    stars = sum(node.get("stargazerCount", 0) for node in (repos.get("nodes") or []))
    print(f"GraphQL stats fetched (private restricted contributions included: {total_restricted})")
    return {
        "contributions": total_contributions,
        "commits": total_commits,
        "repos": repos["totalCount"],
        "stars": stars,
        "followers": u["followers"]["totalCount"],
        "since": u["createdAt"][:4],
    }


def rest_fallback(user: str) -> dict | None:
    headers = {"User-Agent": f"{user}-profile-updater", "Accept": "application/vnd.github+json"}
    try:
        req_u = urllib.request.Request(f"https://api.github.com/users/{user}", headers=headers)
        with urllib.request.urlopen(req_u, timeout=15) as resp:
            u = json.loads(resp.read().decode("utf-8"))

        req_r = urllib.request.Request(
            f"https://api.github.com/users/{user}/repos?per_page=100&type=owner",
            headers=headers,
        )
        with urllib.request.urlopen(req_r, timeout=15) as resp:
            repos = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
        return None

    non_fork = [r for r in repos if not r.get("fork")] if isinstance(repos, list) else []
    stars = sum(r.get("stargazers_count", 0) for r in non_fork)
    return {
        "contributions": SEED_STATS["contributions"],
        "commits": SEED_STATS["commits"],
        "repos": len(non_fork) if non_fork else u.get("public_repos", SEED_STATS["repos"]),
        "stars": stars if non_fork else SEED_STATS["stars"],
        "followers": u.get("followers", SEED_STATS["followers"]),
        "since": (u.get("created_at") or SEED_STATS["since"])[:4],
    }


def fetch_stats(user: str) -> dict:
    token = os.environ.get("ACCESS_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
    if token.strip():
        gql = graphql_query(token.strip(), user)
        if gql is not None:
            return gql
    rest = rest_fallback(user)
    if rest is not None:
        return rest
    return dict(SEED_STATS)


def calendar_diff(start: datetime.date, end: datetime.date) -> tuple[int, int, int]:
    if end < start:
        return 0, 0, 0
    years = end.year - start.year
    months = end.month - start.month
    days = end.day - start.day
    if days < 0:
        prev_month = end.month - 1 or 12
        prev_year = end.year - (1 if end.month == 1 else 0)
        days += calendar.monthrange(prev_year, prev_month)[1]
        months -= 1
    if months < 0:
        months += 12
        years -= 1
    return years, months, days


def format_uptime(start: datetime.date) -> str:
    y, m, d = calendar_diff(start, datetime.date.today())
    return f"Coding since {start.strftime('%b %Y')} ({y}y {m}m {d}d)"


def dot_leader(key: str, value: str, width: int) -> str:
    dots_count = max(2, width - len(key) - len(value) - 2)
    return "." * dots_count


def format_num(val: int | str) -> str:
    return f"{val:,}" if isinstance(val, int) else str(val)


def esc(text: str) -> str:
    return html.escape(text, quote=False)


def render_kv_row(x: int, y: float, key: str, value: str, theme: dict) -> str:
    dots = dot_leader(key, value, LINE_WIDTH)
    return (
        f'<text x="{x}" y="{y:.1f}" xml:space="preserve">'
        f'<tspan fill="{theme["key"]}" font-weight="600">{esc(key)}</tspan>'
        f'<tspan fill="{theme["dots"]}"> {dots} </tspan>'
        f'<tspan fill="{theme["value"]}">{esc(value)}</tspan>'
        f'</text>'
    )


def render_stat_pair(
    x: int,
    y: float,
    k1: str,
    v1: int | str,
    k2: str,
    v2: int | str,
    theme: dict,
) -> str:
    s1 = format_num(v1)
    s2 = format_num(v2)
    d1 = dot_leader(k1, s1, COL_WIDTH)
    d2 = dot_leader(k2, s2, COL_WIDTH)
    gap = " " * COL_GAP
    return (
        f'<text x="{x}" y="{y:.1f}" xml:space="preserve">'
        f'<tspan fill="{theme["key"]}" font-weight="600">{esc(k1)}</tspan>'
        f'<tspan fill="{theme["dots"]}"> {d1} </tspan>'
        f'<tspan fill="{theme["stat_num"]}" font-weight="600">{esc(s1)}</tspan>'
        f'{gap}'
        f'<tspan fill="{theme["key"]}" font-weight="600">{esc(k2)}</tspan>'
        f'<tspan fill="{theme["dots"]}"> {d2} </tspan>'
        f'<tspan fill="{theme["stat_num"]}" font-weight="600">{esc(s2)}</tspan>'
        f'</text>'
    )


def render_section(x: int, y: float, title: str, theme: dict) -> str:
    prefix = f"— {title} "
    dashes = "─" * max(2, LINE_WIDTH - len(prefix))
    return (
        f'<text x="{x}" y="{y:.1f}" xml:space="preserve">'
        f'<tspan fill="{theme["section"]}" font-weight="700">{esc(prefix)}</tspan>'
        f'<tspan fill="{theme["rule"]}">{dashes}</tspan>'
        f'</text>'
    )


def render_ascii_lines(x: int, y_start: float, dy: float, lines: list[list[list[str]]]) -> str:
    out: list[str] = []
    for idx, runs in enumerate(lines):
        if not runs:
            continue
        y = y_start + idx * dy
        parts: list[str] = []
        for color, text in runs:
            escaped = esc(text)
            if color:
                parts.append(f'<tspan fill="{color}">{escaped}</tspan>')
            else:
                parts.append(escaped)
        out.append(f'    <text x="{x}" y="{y:.1f}" xml:space="preserve">{"".join(parts)}</text>')
    return "\n".join(out)


def build_svg(mode: str, ascii_data: dict, stats: dict) -> str:
    t = THEMES[mode]
    width = 1180
    height = 620

    x_ascii = 52
    y_ascii_start = 74.0
    ascii_dy = 8.0

    x_info = 532
    y_info = 84.0
    row_dy = 23.5

    uptime_str = format_uptime(CODING_START)
    ascii_block = render_ascii_lines(x_ascii, y_ascii_start, ascii_dy, ascii_data["lines"])

    rows_svg: list[str] = []
    rows_svg.append(
        f'    <text x="{x_info}" y="{y_info:.1f}" xml:space="preserve">'
        f'<tspan fill="{t["user"]}" font-weight="700">{esc(GH_USER)}</tspan>'
        f'<tspan fill="{t["at"]}">@</tspan>'
        f'<tspan fill="{t["host"]}" font-weight="700">github</tspan>'
        f'</text>'
    )
    y_info += row_dy * 0.85
    rows_svg.append(
        f'    <text x="{x_info}" y="{y_info:.1f}" fill="{t["rule"]}">{"─" * LINE_WIDTH}</text>'
    )
    y_info += row_dy

    profile_rows = [
        ("OS", "Windows, Ubuntu, Manjaro"),
        ("Uptime", uptime_str),
        ("Host", "Xidian University, China"),
        ("Kernel", "Software Engineering Student"),
        ("Research", "Embodied AI / VLM Agents / Robot Sim"),
        ("AI.Workflow", "LLM Agents, VLM, AI Research & Coding"),
        ("Languages", "Python, C, C++"),
        ("Stack.Tools", "Isaac Sim, Git, Linux, Math Modeling"),
        ("Projects", "Embodied-AI-Lab, math-modeling-2026"),
    ]
    for k, v in profile_rows:
        rows_svg.append("    " + render_kv_row(x_info, y_info, k, v, t))
        y_info += row_dy

    y_info += 16.0
    rows_svg.append("    " + render_section(x_info, y_info, "Contact", t))
    y_info += row_dy
    for k, v in (
        ("Email", "G822516634@outlook.com"),
        ("GitHub", f"github.com/{GH_USER}"),
    ):
        rows_svg.append("    " + render_kv_row(x_info, y_info, k, v, t))
        y_info += row_dy

    y_info += 16.0
    rows_svg.append("    " + render_section(x_info, y_info, "GitHub Stats", t))
    y_info += row_dy

    stat_pairs = [
        ("Contributions", stats["contributions"], "Commits", stats["commits"]),
        ("Repositories", stats["repos"], "Stars", stats["stars"]),
        ("Followers", stats["followers"], "Since", stats["since"]),
    ]
    for k1, v1, k2, v2 in stat_pairs:
        rows_svg.append("    " + render_stat_pair(x_info, y_info, k1, v1, k2, v2, t))
        y_info += row_dy

    y_swatch = y_info + 10.0
    swatches_svg = []
    for i, color in enumerate(t["swatches"]):
        sx = x_info + i * 32
        swatches_svg.append(
            f'    <rect x="{sx}" y="{y_swatch:.1f}" width="24" height="14" rx="3.5" fill="{color}"/>'
        )

    info_block = "\n".join(rows_svg)
    swatch_block = "\n".join(swatches_svg)

    outer_rect = (
        f'  <rect x="0" y="0" width="{width}" height="{height}" fill="{t["outer_bg"]}"/>\n'
        if t["outer_bg"]
        else ""
    )

    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">
  <style>
    .mono {{
      font-family: {FONT_FAMILY};
      font-size: 14.5px;
      font-variant-ligatures: none;
      font-feature-settings: "liga" 0, "calt" 0;
    }}
    .ascii {{
      font-family: {FONT_FAMILY};
      font-size: 7.2px;
      font-weight: 600;
      font-variant-ligatures: none;
      font-feature-settings: "liga" 0, "calt" 0;
    }}
    .chrome {{
      font-family: {FONT_FAMILY};
      font-size: 12.5px;
      fill: {t["title_bar"]};
    }}
  </style>

  <!-- Terminal Window Frame -->
{outer_rect}  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" fill="{t["bg"]}" stroke="{t["border"]}" stroke-width="1"/>
  <circle cx="28" cy="24" r="6" fill="#f7768e"/>
  <circle cx="48" cy="24" r="6" fill="#e0af68"/>
  <circle cx="68" cy="24" r="6" fill="#9ece6a"/>
  <text x="{width / 2:.0f}" y="29" text-anchor="middle" class="chrome">fastfetch — {esc(GH_USER)}@github</text>
  <line x1="1" y1="45" x2="{width - 1}" y2="45" stroke="{t["border"]}" stroke-width="1" opacity="0.65"/>

  <!-- Left High-Res Colored ASCII Portrait -->
  <g class="ascii">
{ascii_block}
  </g>

  <!-- Right System / Profile Info -->
  <g class="mono">
{info_block}
  </g>

  <!-- Tokyo Night Terminal Palette -->
  <g>
{swatch_block}
  </g>
</svg>
"""


def main() -> None:
    stats = fetch_stats(GH_USER)
    dark_ascii = json.loads(DARK_ASCII_PATH.read_text(encoding="utf-8"))
    light_ascii = json.loads(LIGHT_ASCII_PATH.read_text(encoding="utf-8"))

    DARK_SVG_PATH.write_text(build_svg("dark", dark_ascii, stats), encoding="utf-8")
    LIGHT_SVG_PATH.write_text(build_svg("light", light_ascii, stats), encoding="utf-8")
    print(f"Updated SVGs for {GH_USER}: {stats}")


if __name__ == "__main__":
    main()

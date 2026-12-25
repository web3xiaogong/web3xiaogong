#!/usr/bin/env python3
"""Zero-dependency GitHub Profile HUD SVG generator for web3xiaogong.

Generates:
  - assets/generated/hud-analytics.svg     (Telemetry + Streak + Top Languages)
  - assets/generated/activity-graph.svg    (31-day contribution area graph)
  - assets/generated/card-<slug>.svg       (Clickable HUD project cards)

Uses only Python standard library + GitHub GraphQL API.
Atomically replaces outputs so transient API failures never wipe existing SVGs.
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import os
import pathlib
import sys
import urllib.error
import urllib.request
from typing import Any

USERNAME_DEFAULT = "web3xiaogong"

# Strictly allowlisted public non-fork repositories (zero private/trading repos).
FEATURED_REPOS: list[dict[str, Any]] = [
    {
        "name": "Forecasting-market-hedging-arbitrage",
        "title": "Forecasting Market Hedging",
        "tagline": "Prediction market hedging playbook & cross-venue research",
        "tags": ["Polymarket", "Research", "Playbook"],
        "accent": "#A855F7",
        "badge": "FLAGSHIP",
    },
    {
        "name": "shopify-crm-sync-middleware",
        "title": "Shopify <-> CRM Sync",
        "tagline": "Bi-directional FastAPI middleware · OAuth2, HMAC & audit log",
        "tags": ["Python", "FastAPI", "OAuth2"],
        "accent": "#00D9FF",
        "badge": "ACTIVE",
    },
    {
        "name": "n8n-claude-lead-triage-kit",
        "title": "n8n + Claude Lead Triage",
        "tagline": "Zero-drop AI lead triage · idempotency, backoff & DLQ alerts",
        "tags": ["Python", "Claude AI", "n8n"],
        "accent": "#00FF9C",
        "badge": "ACTIVE",
    },
    {
        "name": "auto-defi-agent",
        "title": "Auto-DeFi Agent",
        "tagline": "ML-powered DeFi yield optimization agent on BNB Chain",
        "tags": ["Python", "Web3", "BNB Chain"],
        "accent": "#00D9FF",
        "badge": "WEB3",
    },
    {
        "name": "lp-mining-system",
        "title": "LP Mining System",
        "tagline": "Event-driven LP rotation · state machine, ML & Solana exec",
        "tags": ["Python", "Solana", "ML"],
        "accent": "#A855F7",
        "badge": "DEFI",
    },
    {
        "name": "yuqing-monitor",
        "title": "Yuqing Sentiment Monitor",
        "tagline": "Multi-platform scraping -> NLP analysis -> risk grading pipeline",
        "tags": ["Python", "NLP", "Pipeline"],
        "accent": "#00FF9C",
        "badge": "DATA",
    },
]

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    name
    bio
    createdAt
    followers { totalCount }
    following { totalCount }
    starredRepositories { totalCount }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {field: STARGAZERS, direction: DESC}) {
      totalCount
      nodes {
        name
        description
        url
        stargazerCount
        forkCount
        updatedAt
        primaryLanguage { name color }
        languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name color }
          }
        }
      }
    }
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      restrictedContributionsCount
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
            color
          }
        }
      }
    }
  }
}
"""

LANG_PALETTE = {
    "Python": "#00D9FF",
    "JavaScript": "#00FF9C",
    "TypeScript": "#38BDF8",
    "Rust": "#A855F7",
    "HTML": "#C084FC",
    "CSS": "#818CF8",
    "Shell": "#34D399",
    "Dockerfile": "#22D3EE",
}


def esc(val: Any) -> str:
    return html.escape(str(val), quote=True)


def atomic_write(path: pathlib.Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def fetch_graphql(username: str, token: str) -> dict[str, Any]:
    payload = json.dumps({"query": GRAPHQL_QUERY, "variables": {"login": username}}).encode("utf-8")
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=payload,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "web3xiaogong-profile-hud/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"GraphQL request failed: {exc}") from exc
    if "errors" in data or not data.get("data", {}).get("user"):
        raise RuntimeError(f"GraphQL returned error: {data.get('errors', 'missing user')}")
    return data


def flatten_days(user: dict[str, Any]) -> list[dict[str, Any]]:
    weeks = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    days: list[dict[str, Any]] = []
    for w in weeks:
        days.extend(w.get("contributionDays", []))
    days.sort(key=lambda d: d["date"])
    return days


def compute_streaks(days: list[dict[str, Any]]) -> tuple[int, int, int]:
    """Return (current_streak, longest_streak, active_days)."""
    longest = 0
    running = 0
    active_days = 0
    for d in days:
        c = int(d.get("contributionCount", 0))
        if c > 0:
            active_days += 1
            running += 1
            longest = max(longest, running)
        else:
            running = 0

    current = 0
    # Allow today to be 0 without breaking an ongoing streak from yesterday
    idx = len(days) - 1
    if idx >= 0 and int(days[idx].get("contributionCount", 0)) == 0:
        idx -= 1
    while idx >= 0 and int(days[idx].get("contributionCount", 0)) > 0:
        current += 1
        idx -= 1
    return current, longest, active_days


def aggregate_languages(repos: list[dict[str, Any]]) -> list[tuple[str, float, str]]:
    totals: dict[str, int] = {}
    colors: dict[str, str] = {}
    for repo in repos:
        edges = (repo.get("languages") or {}).get("edges") or []
        for edge in edges:
            size = int(edge.get("size", 0))
            node = edge.get("node") or {}
            name = node.get("name")
            if not name or size <= 0:
                continue
            totals[name] = totals.get(name, 0) + size
            colors[name] = LANG_PALETTE.get(name) or node.get("color") or "#00D9FF"
    grand = sum(totals.values())
    if grand <= 0:
        return [("Python", 100.0, "#00D9FF")]
    ranked = sorted(totals.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return [(k, (v / grand) * 100.0, colors[k]) for k, v in ranked]


def render_analytics_svg(user: dict[str, Any]) -> str:
    repos_node = user["repositories"]
    repos = repos_node.get("nodes", [])
    pub_nonfork = int(repos_node.get("totalCount", len(repos)))
    stars = sum(int(r.get("stargazerCount", 0)) for r in repos)
    forks = sum(int(r.get("forkCount", 0)) for r in repos)
    followers = int(user["followers"]["totalCount"])
    starred = int(user["starredRepositories"]["totalCount"])

    cc = user["contributionsCollection"]
    total_contrib = int(cc["contributionCalendar"]["totalContributions"])
    commits = int(cc.get("totalCommitContributions", 0))
    prs = int(cc.get("totalPullRequestContributions", 0))
    issues = int(cc.get("totalIssueContributions", 0))

    days = flatten_days(user)
    cur_streak, long_streak, active_days = compute_streaks(days)
    langs = aggregate_languages(repos)
    now_label = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d UTC")

    # Stacked language distribution bar
    bar_x = 614.0
    bar_w = 250.0
    seg_elems = []
    cur_x = bar_x
    for idx, (lname, pct, lcol) in enumerate(langs):
        seg_w = max(3.0, bar_w * (pct / 100.0))
        if idx == len(langs) - 1:
            seg_w = max(0.0, (bar_x + bar_w) - cur_x)
        seg_elems.append(
            f'<rect x="{cur_x:.1f}" y="82" width="{seg_w:.1f}" height="8" rx="1" fill="{esc(lcol)}"/>'
        )
        cur_x += seg_w

    lang_rows = []
    for i, (lname, pct, lcol) in enumerate(langs[:5]):
        ry = 114 + i * 22
        meter_w = max(3.0, 100.0 * (pct / 100.0))
        lang_rows.append(
            f'<circle cx="619" cy="{ry - 4}" r="3" fill="{esc(lcol)}"/>'
            f'<text x="629" y="{ry}" fill="#E6EDF3" font-size="11.5" class="mono">{esc(lname[:12])}</text>'
            f'<rect x="720" y="{ry - 7}" width="100" height="5" rx="2.5" fill="#152033"/>'
            f'<rect x="720" y="{ry - 7}" width="{min(100.0, meter_w):.1f}" height="5" rx="2.5" fill="{esc(lcol)}"/>'
            f'<text x="864" y="{ry}" text-anchor="end" fill="#9BB0C7" font-size="10.5" class="mono">{pct:4.1f}%</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="240" viewBox="0 0 900 240" role="img" aria-labelledby="an-title an-desc">
  <title id="an-title">GitHub HUD Analytics — {esc(user["login"])}</title>
  <desc id="an-desc">Verified public stats, contribution streaks, and language breakdown</desc>
  <defs>
    <linearGradient id="an-bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#090D16"/>
      <stop offset="100%" stop-color="#080B12"/>
    </linearGradient>
    <pattern id="an-grid" width="30" height="30" patternUnits="userSpaceOnUse">
      <path d="M 30 0 L 0 0 0 30" fill="none" stroke="#00D9FF" stroke-width="0.6" stroke-opacity="0.045"/>
    </pattern>
    <clipPath id="an-clip"><rect width="900" height="240" rx="12"/></clipPath>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, "JetBrains Mono", Menlo, Monaco, Consolas, monospace; }}
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
  </style>

  <g clip-path="url(#an-clip)">
    <rect width="900" height="240" fill="url(#an-bg)"/>
    <rect width="900" height="240" fill="url(#an-grid)"/>

    <!-- Header Strip -->
    <text x="28" y="30" fill="#00D9FF" font-size="11" letter-spacing="1.6" class="mono">04 // GITHUB_ANALYTICS</text>
    <text x="872" y="30" text-anchor="end" fill="#6E7D94" font-size="10" letter-spacing="1" class="mono">SYNCED {esc(now_label)} · LIVE GRAPHQL</text>
    <line x1="28" y1="42" x2="872" y2="42" stroke="#00D9FF" stroke-opacity="0.16" stroke-width="1"/>

    <!-- Panel Dividers -->
    <line x1="300" y1="58" x2="300" y2="216" stroke="#00D9FF" stroke-opacity="0.14" stroke-width="1"/>
    <line x1="592" y1="58" x2="592" y2="216" stroke="#00D9FF" stroke-opacity="0.14" stroke-width="1"/>

    <!-- Panel 1: TELEMETRY -->
    <text x="32" y="70" fill="#00D9FF" font-size="10.5" letter-spacing="1.3" class="mono">TELEMETRY // PUBLIC</text>

    <g class="mono" font-size="12">
      <text x="32" y="102" fill="#8FA3BD">Original Public Repos</text>
      <text x="278" y="102" text-anchor="end" fill="#E6EDF3" font-weight="700">{pub_nonfork}</text>

      <text x="32" y="128" fill="#8FA3BD">Total Stars Earned</text>
      <text x="278" y="128" text-anchor="end" fill="#00FF9C" font-weight="700">{stars}</text>

      <text x="32" y="154" fill="#8FA3BD">Total Forks</text>
      <text x="278" y="154" text-anchor="end" fill="#00D9FF" font-weight="700">{forks}</text>

      <text x="32" y="180" fill="#8FA3BD">Followers</text>
      <text x="278" y="180" text-anchor="end" fill="#E6EDF3" font-weight="700">{followers}</text>

      <text x="32" y="206" fill="#8FA3BD">Starred Repositories</text>
      <text x="278" y="206" text-anchor="end" fill="#A855F7" font-weight="700">{starred}</text>
    </g>

    <!-- Panel 2: STREAK & CONTRIBUTIONS -->
    <text x="322" y="70" fill="#00FF9C" font-size="10.5" letter-spacing="1.3" class="mono">CONTRIBUTIONS // 1Y</text>

    <text x="322" y="114" fill="#E6EDF3" font-size="36" font-weight="700" class="sans">{total_contrib}</text>
    <text x="322" y="132" fill="#6E7D94" font-size="10.5" letter-spacing="0.8" class="mono">TOTAL CONTRIBUTIONS</text>

    <!-- Mini Stat Boxes -->
    <rect x="322" y="148" width="118" height="44" rx="6" fill="#0E1626" stroke="#00FF9C" stroke-opacity="0.25" stroke-width="1"/>
    <text x="334" y="169" fill="#00FF9C" font-size="16" font-weight="700" class="mono">{cur_streak}d</text>
    <text x="334" y="183" fill="#6E7D94" font-size="9.5" class="mono">CURRENT STREAK</text>

    <rect x="450" y="148" width="118" height="44" rx="6" fill="#0E1626" stroke="#A855F7" stroke-opacity="0.28" stroke-width="1"/>
    <text x="462" y="169" fill="#C49BFF" font-size="16" font-weight="700" class="mono">{long_streak}d</text>
    <text x="462" y="183" fill="#6E7D94" font-size="9.5" class="mono">LONGEST STREAK</text>

    <text x="322" y="212" fill="#8FA3BD" font-size="10.5" class="mono">Commits {commits} · PRs {prs} · Issues {issues} · Active {active_days}d</text>

    <!-- Panel 3: LANGUAGES -->
    <text x="614" y="70" fill="#A855F7" font-size="10.5" letter-spacing="1.3" class="mono">TOP_LANGUAGES // BYTES</text>
    <rect x="614" y="82" width="250" height="8" rx="4" fill="#152033"/>
    {''.join(seg_elems)}
    {''.join(lang_rows)}
  </g>

  <rect x="0.5" y="0.5" width="899" height="239" rx="12" fill="none" stroke="#00D9FF" stroke-opacity="0.2" stroke-width="1"/>
  <g fill="none" stroke="#00D9FF" stroke-width="1.5" stroke-opacity="0.72">
    <path d="M 1 16 L 1 1 L 16 1"/>
    <path d="M 884 1 L 899 1 L 899 16"/>
    <path d="M 1 224 L 1 239 L 16 239"/>
    <path d="M 884 239 L 899 239 L 899 224"/>
  </g>
</svg>
'''


def render_activity_graph_svg(user: dict[str, Any]) -> str:
    """Render a sleek 31-day contribution area chart (replaces paid 402 Vercel service)."""
    days = flatten_days(user)
    window = days[-31:] if len(days) >= 31 else days
    if not window:
        window = [{"date": dt.date.today().isoformat(), "contributionCount": 0}]

    counts = [int(d.get("contributionCount", 0)) for d in window]
    dates = [d["date"] for d in window]
    max_val = max(counts)
    y_max = max(4, max_val + (1 if max_val % 2 else 0))
    total_31d = sum(counts)
    active_31d = sum(1 for c in counts if c > 0)
    peak_idx = counts.index(max_val)
    peak_date = dates[peak_idx][5:]  # MM-DD

    # Plot box
    x0, x1 = 62.0, 862.0
    y0, y1 = 76.0, 192.0
    pw = x1 - x0
    ph = y1 - y0
    n = len(window)
    step = pw / max(1, n - 1)

    pts: list[tuple[float, float]] = []
    for i, c in enumerate(counts):
        px = x0 + i * step
        py = y1 - (c / y_max) * ph
        pts.append((px, py))

    line_d = " ".join(f"{'M' if i == 0 else 'L'} {px:.1f} {py:.1f}" for i, (px, py) in enumerate(pts))
    area_d = f"{line_d} L {pts[-1][0]:.1f} {y1:.1f} L {pts[0][0]:.1f} {y1:.1f} Z"

    # Y gridlines (3 steps)
    y_ticks = []
    for frac in (0.0, 0.5, 1.0):
        val = int(round(y_max * frac))
        gy = y1 - frac * ph
        y_ticks.append(
            f'<line x1="{x0:.0f}" y1="{gy:.1f}" x2="{x1:.0f}" y2="{gy:.1f}" stroke="#00D9FF" stroke-opacity="0.09" stroke-width="1" stroke-dasharray="3 5"/>'
            f'<text x="{x0 - 10:.0f}" y="{gy + 4:.1f}" text-anchor="end" fill="#6E7D94" font-size="10" class="mono">{val}</text>'
        )

    # X date labels (every 5 days + last)
    x_ticks = []
    label_indices = sorted(set(list(range(0, n, 6)) + [n - 1]))
    for idx in label_indices:
        px = pts[idx][0]
        lbl = dates[idx][5:]
        x_ticks.append(
            f'<text x="{px:.1f}" y="{y1 + 20:.1f}" text-anchor="middle" fill="#6E7D94" font-size="9.5" class="mono">{esc(lbl)}</text>'
        )

    # Active data dots
    dots = []
    for i, (px, py) in enumerate(pts):
        if counts[i] > 0:
            r = 4.0 if i == peak_idx else 2.5
            col = "#00FF9C" if i == peak_idx else "#00D9FF"
            flt = ' filter="url(#ag-glow)"' if i == peak_idx else ""
            dots.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r}" fill="{col}"{flt}/>')

    peak_px, peak_py = pts[peak_idx]
    peak_label = ""
    if max_val > 0:
        lx = min(max(peak_px, x0 + 48), x1 - 48)
        ly = max(y0 - 8, peak_py - 12)
        peak_label = (
            f'<text x="{lx:.1f}" y="{ly:.1f}" text-anchor="middle" fill="#00FF9C" font-size="10" class="mono">'
            f'PEAK {max_val} ({esc(peak_date)})</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="236" viewBox="0 0 900 236" role="img" aria-labelledby="ag-title ag-desc">
  <title id="ag-title">Developer Activity Graph — Last 31 Days</title>
  <desc id="ag-desc">Daily GitHub contribution activity generated by GitHub Actions</desc>
  <defs>
    <linearGradient id="ag-bg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#090D16"/>
      <stop offset="100%" stop-color="#080B12"/>
    </linearGradient>
    <linearGradient id="ag-line" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#A855F7"/>
      <stop offset="48%" stop-color="#00D9FF"/>
      <stop offset="100%" stop-color="#00FF9C"/>
    </linearGradient>
    <linearGradient id="ag-area" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#00D9FF" stop-opacity="0.28"/>
      <stop offset="100%" stop-color="#00D9FF" stop-opacity="0.01"/>
    </linearGradient>
    <filter id="ag-glow" x="-80%" y="-80%" width="260%" height="260%">
      <feGaussianBlur stdDeviation="2.5" result="b"/>
      <feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge>
    </filter>
    <clipPath id="ag-clip"><rect width="900" height="236" rx="12"/></clipPath>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, "JetBrains Mono", Menlo, Monaco, Consolas, monospace; }}
  </style>

  <g clip-path="url(#ag-clip)">
    <rect width="900" height="236" fill="url(#ag-bg)"/>

    <!-- Header -->
    <text x="28" y="30" fill="#00D9FF" font-size="11" letter-spacing="1.6" class="mono">07 // DEVELOPER_ACTIVITY · 31D</text>
    <text x="872" y="30" text-anchor="end" fill="#9BB0C7" font-size="10.5" class="mono">
      31D: <tspan fill="#00FF9C" font-weight="700">{total_31d}</tspan>  ·  ACTIVE: <tspan fill="#00D9FF" font-weight="700">{active_31d}d</tspan>  ·  PEAK: <tspan fill="#C49BFF" font-weight="700">{max_val}</tspan>
    </text>
    <line x1="28" y1="42" x2="872" y2="42" stroke="#00D9FF" stroke-opacity="0.16" stroke-width="1"/>

    <!-- Grid & Axes -->
    {''.join(y_ticks)}
    {''.join(x_ticks)}

    <!-- Area & Line -->
    <path d="{area_d}" fill="url(#ag-area)"/>
    <path d="{line_d}" fill="none" stroke="url(#ag-line)" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>

    <!-- Points & Peak Label -->
    {''.join(dots)}
    {peak_label}
  </g>

  <rect x="0.5" y="0.5" width="899" height="235" rx="12" fill="none" stroke="#00D9FF" stroke-opacity="0.2" stroke-width="1"/>
  <g fill="none" stroke="#00D9FF" stroke-width="1.5" stroke-opacity="0.72">
    <path d="M 1 16 L 1 1 L 16 1"/>
    <path d="M 884 1 L 899 1 L 899 16"/>
    <path d="M 1 220 L 1 235 L 16 235"/>
    <path d="M 884 235 L 899 235 L 899 220"/>
  </g>
</svg>
'''


def render_project_card_svg(spec: dict[str, Any], repo_data: dict[str, Any] | None) -> str:
    accent = spec["accent"]
    stars = int(repo_data.get("stargazerCount", 0)) if repo_data else 0
    forks = int(repo_data.get("forkCount", 0)) if repo_data else 0
    lang = ((repo_data or {}).get("primaryLanguage") or {}).get("name") or "Markdown"
    lang_col = LANG_PALETTE.get(lang, "#00D9FF")

    tags_svg = []
    tx = 20
    for t in spec["tags"][:3]:
        tw = max(56, len(t) * 7 + 20)
        tags_svg.append(
            f'<rect x="{tx}" y="94" width="{tw}" height="20" rx="4" fill="{esc(accent)}" fill-opacity="0.09" stroke="{esc(accent)}" stroke-opacity="0.3" stroke-width="1"/>'
            f'<text x="{tx + tw / 2:.1f}" y="107.5" text-anchor="middle" fill="#D2DCE8" font-size="9.5" class="mono">{esc(t)}</text>'
        )
        tx += tw + 8

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="438" height="132" viewBox="0 0 438 132" role="img" aria-label="{esc(spec['title'])}">
  <title>{esc(spec['title'])}</title>
  <defs>
    <linearGradient id="pc-bg-{esc(spec['name'])}" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0B111E"/>
      <stop offset="100%" stop-color="#080B12"/>
    </linearGradient>
    <clipPath id="pc-clip-{esc(spec['name'])}"><rect width="438" height="132" rx="10"/></clipPath>
  </defs>
  <style>
    .mono {{ font-family: ui-monospace, SFMono-Regular, "JetBrains Mono", Menlo, Monaco, Consolas, monospace; }}
    .sans {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; }}
  </style>

  <g clip-path="url(#pc-clip-{esc(spec['name'])})">
    <rect width="438" height="132" fill="url(#pc-bg-{esc(spec['name'])})"/>
    <rect x="0" y="0" width="3" height="132" fill="{esc(accent)}" opacity="0.88"/>

    <!-- Badge -->
    <rect x="342" y="16" width="76" height="18" rx="3" fill="{esc(accent)}" fill-opacity="0.12" stroke="{esc(accent)}" stroke-opacity="0.4" stroke-width="1"/>
    <text x="380" y="28.5" text-anchor="middle" fill="{esc(accent)}" font-size="9" letter-spacing="1" class="mono">{esc(spec['badge'])}</text>

    <!-- Title & Desc -->
    <text x="20" y="34" fill="#E6EDF3" font-size="16" font-weight="700" class="sans">{esc(spec['title'])}</text>
    <text x="20" y="54" fill="#6E7D94" font-size="10.5" class="mono">{esc(spec['name'])}</text>
    <text x="20" y="77" fill="#9BB0C7" font-size="11.5" class="sans">{esc(spec['tagline'])}</text>

    <!-- Tags -->
    {''.join(tags_svg)}

    <!-- Live Metrics -->
    <g class="mono" font-size="10.5" text-anchor="end">
      <text x="418" y="108" fill="#8FA3BD"><tspan fill="{esc(lang_col)}">●</tspan> {esc(lang)} · <tspan fill="#00FF9C">★ {stars}</tspan> · <tspan fill="#9BB0C7">⑂ {forks}</tspan></text>
    </g>
  </g>

  <rect x="0.5" y="0.5" width="437" height="131" rx="10" fill="none" stroke="{esc(accent)}" stroke-opacity="0.24" stroke-width="1"/>
  <g fill="none" stroke="{esc(accent)}" stroke-width="1.2" stroke-opacity="0.7">
    <path d="M 424 1 L 437 1 L 437 14"/>
    <path d="M 424 131 L 437 131 L 437 118"/>
  </g>
</svg>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate GitHub Profile HUD SVGs.")
    parser.add_argument("--username", default=os.environ.get("GH_USERNAME", USERNAME_DEFAULT))
    parser.add_argument("--out-dir", default="assets/generated")
    parser.add_argument("--input-json", default="", help="Optional local GraphQL JSON snapshot for offline generation.")
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir)

    if args.input_json:
        raw = json.loads(pathlib.Path(args.input_json).read_text(encoding="utf-8"))
    else:
        token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""
        if not token:
            print("ERROR: GITHUB_TOKEN is required when --input-json is not provided.", file=sys.stderr)
            return 1
        raw = fetch_graphql(args.username, token)

    user = raw["data"]["user"]
    repos_by_name = {r["name"]: r for r in user["repositories"].get("nodes", [])}

    atomic_write(out_dir / "hud-analytics.svg", render_analytics_svg(user))
    atomic_write(out_dir / "activity-graph.svg", render_activity_graph_svg(user))

    cards_dir = out_dir / "projects"
    for spec in FEATURED_REPOS:
        repo_data = repos_by_name.get(spec["name"])
        atomic_write(cards_dir / f"{spec['name']}.svg", render_project_card_svg(spec, repo_data))

    print(f"OK: Generated HUD SVGs for @{user['login']} in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Zero-dependency editorial poster SVG generator for web3xiaogong.

Produces clean, magazine-grade matte obsidian SVGs (inspired by Colorlib editorial
newsletters): NO box borders, NO corner brackets, NO rainbow neon badges.

Outputs:
  - assets/generated/work-01.svg .. work-04.svg   (Clickable story rows)
  - assets/generated/poster-ledger.svg            (Stack index + live GraphQL facts)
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

# Curated editorial selection — strictly public non-fork repositories.
FEATURED_WORK: list[dict[str, Any]] = [
    {
        "idx": "01",
        "name": "Forecasting-market-hedging-arbitrage",
        "kicker": "playbook",
        "title": "Forecasting Market Hedging",
        "line1": "Hedging strategies and cross-venue arbitrage notes for prediction markets,",
        "line2": "written from real Polymarket and Opinion mechanics.",
    },
    {
        "idx": "02",
        "name": "shopify-crm-sync-middleware",
        "kicker": "backend · fastapi",
        "title": "Shopify ↔ CRM Sync Middleware",
        "line1": "Bi-directional Python FastAPI sync service with OAuth2 auto-refresh,",
        "line2": "cursor pagination, HMAC webhook verification, and SQLite audit logging.",
    },
    {
        "idx": "03",
        "name": "n8n-claude-lead-triage-kit",
        "kicker": "automation · ai",
        "title": "n8n + Claude Lead Triage Kit",
        "line1": "Zero-drop AI lead triage and CRM sync workflow featuring SHA-256",
        "line2": "idempotency, 429 exponential backoff, DLQ alerts, and pytest coverage.",
    },
    {
        "idx": "04",
        "name": "tech-ip-radar",
        "kicker": "product · fastapi",
        "title": "Tech IP Opportunity Radar",
        "line1": "A decision tool for technical creators combining six-dimension topic",
        "line2": "scoring, compliance keyword screening, and content diagnostics.",
    },
]

GRAPHQL_QUERY = """
query($login: String!) {
  user(login: $login) {
    login
    followers { totalCount }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false, privacy: PUBLIC, orderBy: {field: STARGAZERS, direction: DESC}) {
      totalCount
      nodes {
        name
        stargazerCount
        forkCount
        primaryLanguage { name }
        languages(first: 6, orderBy: {field: SIZE, direction: DESC}) {
          edges {
            size
            node { name }
          }
        }
      }
    }
    contributionsCollection {
      contributionCalendar {
        totalContributions
      }
    }
  }
}
"""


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
            "User-Agent": "web3xiaogong-editorial-poster/2.0",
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


def primary_language_share(repos: list[dict[str, Any]]) -> tuple[str, float]:
    totals: dict[str, int] = {}
    for repo in repos:
        edges = (repo.get("languages") or {}).get("edges") or []
        for edge in edges:
            size = int(edge.get("size", 0))
            name = (edge.get("node") or {}).get("name")
            if name and size > 0:
                totals[name] = totals.get(name, 0) + size
    grand = sum(totals.values())
    if grand <= 0:
        return "Python", 100.0
    top_name, top_bytes = max(totals.items(), key=lambda kv: kv[1])
    return top_name, (top_bytes / grand) * 100.0


def render_work_row(spec: dict[str, Any], repo_data: dict[str, Any] | None, is_first: bool) -> str:
    stars = int(repo_data.get("stargazerCount", 0)) if repo_data else 0
    forks = int(repo_data.get("forkCount", 0)) if repo_data else 0
    meta_suffix = f" · {stars} ★" if stars > 0 else ""
    if forks > 0:
        meta_suffix += f" · {forks} forks"
    kicker = f"{spec['idx']} · {spec['kicker']}{meta_suffix}"

    # Editorial section header lives cleanly on row 01
    if is_first:
        h = 178
        eyebrow = (
            '<line x1="64" y1="22" x2="836" y2="22" stroke="#1E222B" stroke-width="1"/>'
            '<text x="64" y="54" fill="#22D3EE" font-size="11" font-weight="600" letter-spacing="2.1" class="display">SELECTED WORK</text>'
            '<text x="836" y="54" text-anchor="end" fill="#4B5563" font-size="10.5" letter-spacing="0.5" class="mono">01 — 04 / public repos</text>'
        )
        y_kicker, y_title, y_l1, y_l2, y_arrow = 88, 118, 143, 164, 116
    else:
        h = 128
        eyebrow = '<line x1="64" y1="10" x2="836" y2="10" stroke="#1A1E26" stroke-width="1"/>'
        y_kicker, y_title, y_l1, y_l2, y_arrow = 40, 70, 95, 116, 68

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="{h}" viewBox="0 0 900 {h}" role="img" aria-label="{esc(spec['title'])}">
  <title>{esc(spec['title'])}</title>
  <style>
    .display {{ font-family: "Inter", "Helvetica Neue", Helvetica, "PingFang SC", Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; }}
  </style>
  <rect width="900" height="{h}" fill="#0A0B0F"/>
  {eyebrow}
  <text x="64" y="{y_kicker}" fill="#22D3EE" font-size="12" letter-spacing="0.3" class="mono">{esc(kicker)}</text>
  <text x="64" y="{y_title}" fill="#F3F4F6" font-size="23" font-weight="700" letter-spacing="-0.45" class="display">{esc(spec['title'])}</text>
  <text x="64" y="{y_l1}" fill="#9CA3AF" font-size="14.2" class="display">{esc(spec['line1'])}</text>
  <text x="64" y="{y_l2}" fill="#9CA3AF" font-size="14.2" class="display">{esc(spec['line2'])}</text>
  <text x="836" y="{y_arrow}" text-anchor="end" fill="#4B5563" font-size="18" class="mono">↗</text>
</svg>
'''


def render_ledger_svg(user: dict[str, Any]) -> str:
    repos_node = user["repositories"]
    repos = repos_node.get("nodes", [])
    pub_nonfork = int(repos_node.get("totalCount", len(repos)))
    stars = sum(int(r.get("stargazerCount", 0)) for r in repos)
    contrib = int(user["contributionsCollection"]["contributionCalendar"]["totalContributions"])
    top_lang, top_pct = primary_language_share(repos)
    synced = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d")

    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="248" viewBox="0 0 900 248" role="img" aria-labelledby="ld-title">
  <title id="ld-title">Stack and verified GitHub ledger</title>
  <style>
    .display {{ font-family: "Inter", "Helvetica Neue", Helvetica, Arial, sans-serif; }}
    .mono {{ font-family: ui-monospace, SFMono-Regular, "SF Mono", Menlo, Consolas, monospace; }}
  </style>
  <rect width="900" height="248" fill="#0A0B0F"/>
  <line x1="64" y1="22" x2="836" y2="22" stroke="#1E222B" stroke-width="1"/>

  <text x="64" y="54" fill="#22D3EE" font-size="11" font-weight="600" letter-spacing="2.1" class="display">STACK &amp; LEDGER</text>
  <text x="836" y="54" text-anchor="end" fill="#4B5563" font-size="10.5" letter-spacing="0.4" class="mono">github graphql · {esc(synced)}</text>

  <!-- Left column: calm aligned monospace stack -->
  <g font-size="12.5" class="mono">
    <text x="64" y="96" fill="#6B7280">langs</text>
    <text x="150" y="96" fill="#E5E7EB">Python · TypeScript · Rust · JS</text>

    <text x="64" y="128" fill="#6B7280">backend</text>
    <text x="150" y="128" fill="#E5E7EB">FastAPI · Docker · Postgres · Linux</text>

    <text x="64" y="160" fill="#6B7280">web3</text>
    <text x="150" y="160" fill="#E5E7EB">EVM / BSC · Solana · ethers · viem</text>

    <text x="64" y="192" fill="#6B7280">agents</text>
    <text x="150" y="192" fill="#E5E7EB">Claude API · OpenAI · n8n · Actions</text>
  </g>

  <!-- Vertical hairline divider -->
  <line x1="484" y1="78" x2="484" y2="206" stroke="#1E222B" stroke-width="1"/>

  <!-- Right column: 2x2 quiet typographic figures (explicit units & source) -->
  <g class="display">
    <text x="524" y="114" fill="#F3F4F6" font-size="38" font-weight="700" letter-spacing="-1.2">{pub_nonfork}</text>
    <text x="524" y="132" fill="#6B7280" font-size="11" letter-spacing="0.3" class="mono">original public repos</text>

    <text x="704" y="114" fill="#F3F4F6" font-size="38" font-weight="700" letter-spacing="-1.2">{stars}</text>
    <text x="704" y="132" fill="#6B7280" font-size="11" letter-spacing="0.3" class="mono">stars earned</text>

    <text x="524" y="186" fill="#F3F4F6" font-size="38" font-weight="700" letter-spacing="-1.2">{contrib}</text>
    <text x="524" y="204" fill="#6B7280" font-size="11" letter-spacing="0.3" class="mono">contributions (1y)</text>

    <text x="704" y="186" fill="#22D3EE" font-size="38" font-weight="700" letter-spacing="-1.2">{top_pct:.0f}%</text>
    <text x="704" y="204" fill="#6B7280" font-size="11" letter-spacing="0.3" class="mono">{esc(top_lang.lower())} by bytes</text>
  </g>

  <text x="64" y="232" fill="#4B5563" font-size="10.5" class="mono">live contribution graph below ↓</text>
</svg>
'''


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate editorial poster SVGs for GitHub Profile.")
    parser.add_argument("--username", default=os.environ.get("GH_USERNAME", USERNAME_DEFAULT))
    parser.add_argument("--out-dir", default="assets/generated")
    parser.add_argument("--input-json", default="")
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

    for idx, spec in enumerate(FEATURED_WORK):
        svg = render_work_row(spec, repos_by_name.get(spec["name"]), is_first=(idx == 0))
        atomic_write(out_dir / f"work-{spec['idx']}.svg", svg)

    atomic_write(out_dir / "poster-ledger.svg", render_ledger_svg(user))
    print(f"OK: Generated editorial poster SVGs for @{user['login']} in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

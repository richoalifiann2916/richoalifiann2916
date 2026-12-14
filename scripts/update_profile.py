#!/usr/bin/env python3
"""Refreshes the live parts of the profile from the GitHub API.

Writes:
  assets/pulse.svg      weekly commit chart + headline numbers
  assets/languages.svg  language mix across my own (non-fork) repositories
  README.md             the table between the <!-- recent:start/end --> markers

Token handling: with a personal token in GH_TOKEN the script also sees private
repositories, but they only ever show up as an anonymous count. With the default
Actions token it sees public repositories only.
"""
import datetime as dt
import html
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

OWNER = os.environ.get("PROFILE_OWNER", "richoalifiann2916")
TOKEN = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN") or ""
API = "https://api.github.com"
ROOT = pathlib.Path(__file__).resolve().parent.parent
WEEKS = 26
TABLE_ROWS = 6


# ---------------------------------------------------------------- api

def request(path, params=None):
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": f"{OWNER}-profile",
    }
    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as resp:
                return json.load(resp)
        except urllib.error.HTTPError as err:
            if err.code in (500, 502, 503) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise


def paged(path, params=None, pages=5):
    out = []
    for page in range(1, pages + 1):
        chunk = request(path, {**(params or {}), "per_page": 100, "page": page})
        out += chunk
        if len(chunk) < 100:
            break
    return out


def list_repos():
    try:
        repos = paged("/user/repos", {"affiliation": "owner", "visibility": "all", "sort": "pushed"})
        repos = [r for r in repos if r["owner"]["login"].lower() == OWNER.lower()]
        if repos:
            return repos
    except urllib.error.HTTPError:
        pass
    return paged(f"/users/{OWNER}/repos", {"type": "owner", "sort": "pushed"})


def my_commits(full_name, since):
    try:
        items = paged(
            f"/repos/{full_name}/commits",
            {"author": OWNER, "since": since.strftime("%Y-%m-%dT%H:%M:%SZ")},
            pages=4,
        )
    except urllib.error.HTTPError as err:
        if err.code in (404, 409):  # gone, or empty repository
            return []
        raise
    out = []
    for item in items:
        when = dt.datetime.strptime(item["commit"]["author"]["date"], "%Y-%m-%dT%H:%M:%SZ")
        out.append((when.replace(tzinfo=dt.timezone.utc), item["commit"]["message"].split("\n")[0]))
    return sorted(out, reverse=True)


def language_bytes(full_name):
    try:
        return request(f"/repos/{full_name}/languages")
    except urllib.error.HTTPError:
        return {}


# ---------------------------------------------------------------- collect

def collect(now):
    monday = (now - dt.timedelta(days=now.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    first_week = monday - dt.timedelta(weeks=WEEKS - 1)
    month_ago = now - dt.timedelta(days=30)

    weekly = [0] * WEEKS
    projects = []
    languages = Counter()

    for repo in list_repos():
        if repo.get("archived") or repo.get("disabled"):
            continue
        pushed = dt.datetime.strptime(repo["pushed_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.timezone.utc)
        if not repo["fork"]:
            for lang, size in language_bytes(repo["full_name"]).items():
                if lang not in IGNORED_LANGUAGES:
                    languages[lang] += size
        if pushed < first_week:
            continue
        commits = my_commits(repo["full_name"], first_week)
        if not commits:
            continue
        for when, _ in commits:
            week_of = (when - dt.timedelta(days=when.weekday())).date()
            idx = WEEKS - 1 - (monday.date() - week_of).days // 7
            if 0 <= idx < WEEKS:
                weekly[idx] += 1
        projects.append({
            "name": repo["name"],
            "url": repo["html_url"],
            "private": repo["private"],
            "fork": repo["fork"],
            "language": repo.get("language") or "",
            "last": commits[0][0],
            "message": commits[0][1],
            "recent": sum(1 for when, _ in commits if when >= month_ago),
            "total": len(commits),
        })

    projects.sort(key=lambda p: p["last"], reverse=True)
    return monday, weekly, projects, languages


# ---------------------------------------------------------------- readme table

def clean(text, limit=62):
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return html.escape(text, quote=False).replace("|", "/").replace("[", "(").replace("]", ")")


def short_date(when, now):
    stamp = f"{when.day} {when.strftime('%b')}"
    return stamp if when.year == now.year else f"{stamp} {when.year}"


def recent_table(projects, now):
    public = [p for p in projects if not p["private"]]
    private = [p for p in projects if p["private"]]
    lines = [
        "| Project | Latest change | Language | 30 days | Updated |",
        "| :-- | :-- | :-- | --: | --: |",
    ]
    for p in public[:TABLE_ROWS]:
        tag = " <sub>fork</sub>" if p["fork"] else ""
        lines.append(
            f"| [{p['name']}]({p['url']}){tag} | {clean(p['message'])} | {p['language'] or '·'} "
            f"| {p['recent'] or '·'} | {short_date(p['last'], now)} |"
        )
    if not public:
        lines.append("| · | Nothing public this period | · | · | · |")
    out = "\n".join(lines)
    if private:
        busy = sum(p["recent"] for p in private)
        noun = "project" if len(private) == 1 else "projects"
        out += f"\n\nAlso {len(private)} private {noun} in progress, {busy} commits in the last 30 days."
    return out


def write_readme(table):
    path = ROOT / "README.md"
    text = path.read_text(encoding="utf-8")
    pattern = re.compile(r"(<!-- recent:start -->).*?(<!-- recent:end -->)", re.S)
    if not pattern.search(text):
        raise SystemExit("README.md is missing the recent:start / recent:end markers")
    path.write_text(pattern.sub(lambda m: f"{m.group(1)}\n{table}\n{m.group(2)}", text), encoding="utf-8")


# ---------------------------------------------------------------- svg

STYLE = """<style>
  .num { fill: #7d889b; font: 600 26px ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif; }
  .lbl { fill: #7d889b; font: 400 11px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; letter-spacing: 1px; }
  .txt { fill: #7d889b; font: 400 12px ui-sans-serif, system-ui, -apple-system, 'Segoe UI', sans-serif; }
  .bar { fill: #5b7cfa; }
  .base { stroke: #7d889b; stroke-opacity: .35; }
</style>"""

# notebook JSON is mostly output blobs and would swamp the real language mix
IGNORED_LANGUAGES = {"Jupyter Notebook"}

PALETTE = ["#5b7cfa", "#2fbfa8", "#8b6ff0", "#d96bd6", "#e0a526", "#e2733a", "#7d889b"]


def pulse_svg(monday, weekly, projects, now):
    width, height = 830, 214
    left, span, top, floor = 20, 790, 92, 172
    step = span / WEEKS
    peak = max(weekly) or 1
    month_ago = now - dt.timedelta(days=30)
    active = sum(1 for p in projects if p["last"] >= month_ago)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="Commits per week over the last {WEEKS} weeks">',
        STYLE,
    ]
    for x, number, label in (
        (left, sum(weekly), f"COMMITS / {WEEKS} WEEKS"),
        (left + 250, active, "ACTIVE PROJECTS / 30 DAYS"),
        (left + 520, max(weekly), "BUSIEST WEEK"),
    ):
        parts.append(f'<text class="num" x="{x}" y="38">{number}</text>')
        parts.append(f'<text class="lbl" x="{x}" y="58">{label}</text>')

    for i, count in enumerate(weekly):
        h = max(3, round((floor - top) * count / peak))
        x = left + i * step + (step - 20) / 2
        opacity = 0.22 if count == 0 else 0.45 + 0.55 * count / peak
        if i == WEEKS - 1 and count:
            opacity = 1
        parts.append(
            f'<rect class="bar" x="{x:.1f}" y="{floor - h}" width="20" height="{h}" rx="3" opacity="{opacity:.2f}"/>'
        )
        week_start = monday - dt.timedelta(weeks=WEEKS - 1 - i)
        previous = week_start - dt.timedelta(weeks=1)
        if i == 0 or week_start.month != previous.month:
            parts.append(f'<text class="lbl" x="{x:.1f}" y="{floor + 20}">{week_start.strftime("%b").upper()}</text>')

    parts.append(f'<line class="base" x1="{left}" x2="{left + span}" y1="{floor + 4}" y2="{floor + 4}"/>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


def languages_svg(languages):
    total = sum(languages.values()) or 1
    ranked = languages.most_common()
    top, rest = ranked[:6], sum(size for _, size in ranked[6:])
    shares = [(name, size / total) for name, size in top]
    if rest:
        shares.append(("Other", rest / total))

    width, left, span = 830, 20, 790
    rows = (len(shares) + 3) // 4
    height = 74 + rows * 24
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'role="img" aria-label="Language mix">',
        STYLE,
        f'<defs><clipPath id="r"><rect x="{left}" y="22" width="{span}" height="10" rx="5"/></clipPath></defs>',
        '<text class="lbl" x="20" y="14">LANGUAGES</text>',
        '<g clip-path="url(#r)">',
    ]
    x = float(left)
    for i, (_, share) in enumerate(shares):
        w = span * share
        colour = PALETTE[min(i, len(PALETTE) - 1)] if shares[i][0] != "Other" else PALETTE[-1]
        parts.append(f'<rect x="{x:.1f}" y="22" width="{w + 0.5:.1f}" height="10" fill="{colour}"/>')
        x += w
    parts.append("</g>")
    for i, (name, share) in enumerate(shares):
        col, row = i % 4, i // 4
        cx, cy = left + col * 198, 60 + row * 24
        colour = PALETTE[min(i, len(PALETTE) - 1)] if name != "Other" else PALETTE[-1]
        parts.append(f'<circle cx="{cx + 4}" cy="{cy - 4}" r="4" fill="{colour}"/>')
        parts.append(f'<text class="txt" x="{cx + 14}" y="{cy}">{html.escape(name)}  <tspan class="lbl">{share * 100:.1f}%</tspan></text>')
    parts.append("</svg>")
    return "\n".join(parts) + "\n"


# ---------------------------------------------------------------- main

def main():
    now = dt.datetime.now(dt.timezone.utc)
    monday, weekly, projects, languages = collect(now)
    assets = ROOT / "assets"
    assets.mkdir(exist_ok=True)
    (assets / "pulse.svg").write_text(pulse_svg(monday, weekly, projects, now), encoding="utf-8")
    (assets / "languages.svg").write_text(languages_svg(languages), encoding="utf-8")
    write_readme(recent_table(projects, now))
    print(f"{len(projects)} active projects, {sum(weekly)} commits in {WEEKS} weeks")


if __name__ == "__main__":
    main()

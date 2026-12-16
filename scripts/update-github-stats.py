import json
import os
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from math import log1p
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from profile_svg import heading, label, panel, reveal, svg


def github(path, *, token=None, body=None, **params):
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    query = "?" + urlencode(params) if params else ""
    data = json.dumps(body).encode() if body is not None else None
    with urlopen(
        Request(f"https://api.github.com{path}{query}", data=data, headers=headers), timeout=30
    ) as response:
        return json.load(response)


def contribution_calendar(login, start, now, token):
    query = """
      query($from: DateTime!, $to: DateTime!) {
        viewer {
          login
          contributionsCollection(from: $from, to: $to) {
            contributionCalendar {
              totalContributions
              weeks { contributionDays { date contributionLevel } }
            }
          }
        }
      }
    """
    response = github(
        "/graphql",
        token=token,
        body={"query": query, "variables": {"from": f"{start}T00:00:00Z", "to": now.isoformat()}},
    )
    if response.get("errors"):
        raise ValueError("GitHub could not load the authenticated user's contribution calendar")
    viewer = response["data"]["viewer"]
    if viewer["login"].casefold() != login.casefold():
        raise ValueError("PROFILE_STATS_TOKEN must belong to the profile owner")
    calendar = viewer["contributionsCollection"]["contributionCalendar"]
    scale = {
        "NONE": 0,
        "FIRST_QUARTILE": 1,
        "SECOND_QUARTILE": 2,
        "THIRD_QUARTILE": 3,
        "FOURTH_QUARTILE": 4,
    }
    levels = {
        date.fromisoformat(day["date"]): scale[day["contributionLevel"]]
        for week in calendar["weeks"]
        for day in week["contributionDays"]
    }
    return calendar["totalContributions"], levels


def search_count(kind, query, token):
    result = github(f"/search/{kind}", q=query, per_page=1, token=token)
    if result["incomplete_results"]:
        raise ValueError(f"GitHub returned incomplete {kind} search results")
    return result["total_count"]


def original_repositories(token):
    # Filter at the API boundary. Only public, non-fork repositories enter the SVG.
    query = """
      query($cursor: String) {
        viewer {
          repositories(first: 100, after: $cursor, privacy: PUBLIC,
                       ownerAffiliations: [OWNER], isFork: false) {
            pageInfo { hasNextPage endCursor }
            nodes {
              name stargazerCount
              latestRelease { tagName isDraft isPrerelease }
              languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
                totalSize
                edges { size node { name } }
              }
            }
          }
        }
      }
    """
    cursor = None
    while True:
        response = github("/graphql", token=token, body={"query": query, "variables": {"cursor": cursor}})
        if response.get("errors"):
            raise ValueError("GitHub could not load public repository statistics")
        repos = response["data"]["viewer"]["repositories"]
        yield from repos["nodes"]
        if not repos["pageInfo"]["hasNextPage"]:
            return
        cursor = repos["pageInfo"]["endCursor"]


def language_shares(repos):
    sizes = Counter()
    total = 0
    for repo in repos:
        languages = repo["languages"]
        total += languages["totalSize"]
        for edge in languages["edges"]:
            sizes[edge["node"]["name"]] += edge["size"]
    top = sizes.most_common(5)
    rest = total - sum(size for _, size in top)
    if rest:
        top.append(("Other", rest))
    return [(name, size / total) for name, size in top] if total else []


def bars(counts):
    parts = [
        panel(0, 0, 439, 237),
        heading(21, 33, "stats"),
        label(418, 32, "log scale", 12, "sub", "end"),
        label(138, 56, "past 365 days", 12, "sub", "middle"),
        label(343, 56, "current totals", 12, "sub", "middle"),
        '<path d="M261 46V217" stroke="var(--edge)"/>',
    ]
    maximum = max(1, *counts.values())
    for i, (name, value) in enumerate(counts.items()):
        x = 56 + 82 * i
        height = round(13 * log1p(value) / log1p(maximum)) if value else 0
        parts.append(label(x, 214, name, 14, anchor="middle"))
        for j in range(height):
            color = ("low", "mid", "high", "accent")[j * 4 // height]
            block = f'<rect x="{x - 24}" y="{181 - j * 8}" width="48" height="7" rx="1" fill="var(--{color})"/>'
            parts.append(reveal(block, 0.08 * i + 0.045 * j))
        parts.append(
            reveal(
                label(x, 180 - height * 8, f"{value:,}", 15, anchor="middle", bold=True),
                0.08 * i + 0.045 * height,
            )
        )
    return "".join(parts)


LANGUAGE_STYLE = """
  svg { --lang0:#ec2833; --lang1:#ff6656; --lang2:#ffac94; --lang3:#ffe6dd; --lang4:#ce5870; --lang5:#966471 }
  @media (prefers-color-scheme:light) {
    svg { --lang0:#bf1327; --lang1:#eb4332; --lang2:#bc603d; --lang3:#813046; --lang4:#c64376; --lang5:#684951 }
  }
"""


def waffle(shares):
    parts = [panel(451, 0, 389, 237), heading(472, 33, "repository languages")]
    if not shares:
        return "".join(parts) + label(472, 130, "No language data", color="sub")
    cumulative = 0
    first = 0
    for i, (name, share) in enumerate(shares):
        cumulative += share
        end = round(cumulative * 100)
        color = f"var(--lang{i})"
        for n in range(first, end):
            row, col = divmod(n, 10)
            block = f'<rect x="{473 + col * 16}" y="{56 + row * 16}" width="14" height="14" rx="2" fill="{color}"/>'
            parts.append(reveal(block, n * 0.009))
        first = end
        y = 71 + i * 27
        parts.append(f'<rect x="653" y="{y - 10}" width="10" height="10" rx="2" fill="{color}"/>')
        name = name if len(name) <= 11 else name[:10] + "…"
        parts.append(label(670, y, name, 13))
        parts.append(label(819, y, f"{share:.1%}", 13, "sub", "end"))
    return "".join(parts)


def streaks(levels, today):
    current = best = 0
    best_end = end = None
    for offset in range(364, -1, -1):
        day = today - timedelta(days=offset)
        if levels.get(day):
            current += 1
            end = day
            if current >= best:
                best, best_end = current, day
        elif day != today:
            current, end = 0, None
    return (current, end), (best, best_end)


def calendar(levels, today, total):
    current, best = streaks(levels, today)
    parts = [panel(0, 249, 840, 185), heading(21, 282, "streak")]
    for i, weekday in enumerate(("Mon", "Wed", "Fri")):
        parts.append(label(21, 337 + i * 22, weekday, 12, "sub"))
    first = today - timedelta(days=364)
    offset = (first.weekday() + 1) % 7
    colors = ["off", "low", "mid", "high", "peak"]
    cells = []
    for i in range(365):
        day = first + timedelta(days=i)
        week, weekday = divmod(i + offset, 7)
        x, y = 55 + week * 11, 318 + weekday * 11
        if day.day == 1 and week < 52:
            parts.append(label(x, 309, day.strftime("%b"), 12, "sub"))
        color = colors[levels.get(day, 0)]
        outline = (
            ' stroke="var(--fg)" stroke-width=".8"'
            if best[1] and 0 <= (best[1] - day).days < best[0]
            else ""
        )
        cells.append(
            f'<rect x="{x}" y="{y}" width="9" height="9" rx="1.7" fill="var(--{color})"{outline}/>'
        )
        if weekday == 6 or day == today:
            parts.append(reveal("".join(cells), week * 0.017))
            cells.clear()
    parts += [
        label(55, 418, "Public + private · 365 days", 12, "sub"),
        label(634, 418, "Outline = longest streak", 12, "sub", "end"),
        label(657, 284, f"{total:,}", 21, "accent", bold=True),
        label(657, 301, "contributions", 13, "sub"),
    ]
    for i, (name, (count, end)) in enumerate([("current", current), ("longest", best)]):
        y = 338 + i * 54
        dates = ""
        if end:
            start = end - timedelta(days=count - 1)
            dates = f"{start:%b %d} – {end:%b %d}"
        unit = "day" if count == 1 else "days"
        parts.append(label(657, y, f"{count} {unit}", 18, bold=True))
        parts.append(label(657, y + 17, name + " " + dates, 12, "sub"))
    return "".join(parts)


def askterm_release(repos):
    release = next((r["latestRelease"] for r in repos if r["name"] == "homebrew-askterm"), None)
    tag = "releases"
    if release and not release["isDraft"] and not release["isPrerelease"]:
        tag = release["tagName"]
    caption = f"AskTerm {tag}" if len(tag) <= 9 else "AskTerm releases"
    x = round((201 - 30 - len(caption) * 8.4) / 2)
    icon = (
        f'<g transform="translate({x} 20)" fill="none" stroke="var(--accent)" stroke-width="2">'
        '<path d="M2 3h10l10 10-9 9L2 11Z" stroke-linejoin="round"/>'
        '<circle cx="7.5" cy="8" r="1.5"/></g>'
    )
    underline = (
        f'<path d="M{x + 30} 43H{201 - x}" stroke="var(--high)" stroke-width="2" stroke-dasharray="4 3"/>'
    )
    content = (
        panel(0, 0, 201, 64) + icon + label(x + 30, 37, caption, 14, bold=True) + reveal(underline, 0.3)
    )
    return svg(f"AskTerm · {tag}", 64, content, width=201)


def footer(repos, total):
    top = sorted(
        (r for r in repos if r["stargazerCount"]),
        key=lambda r: (-r["stargazerCount"], r["name"].casefold()),
    )[:3]
    names = "   ".join(f"{r['name'][:16]} ★{r['stargazerCount']}" for r in top)
    parts = [
        panel(0, 0, 840, 116),
        label(23, 33, "$", 17, "accent", bold=True),
        label(43, 33, "git push origin main", 17, bold=True),
        label(817, 33, names, 13, "sub", "end"),
        reveal(label(23, 61, f"Writing objects: 100% ({total:,}/{total:,}), done.", 14, "sub"), 1.1),
    ]
    for i in range(56):
        block = f'<rect x="{24 + 11 * i}" y="80" width="9" height="10" rx="2" fill="var(--high)"/>'
        parts.append(reveal(block, i * 0.02))
    parts.append(reveal(label(802, 90, "Everything up-to-date", 12, "accent", "end"), 1.2))
    parts.append(reveal('<rect x="810" y="79" width="7" height="13" fill="var(--accent)"/>', 1.4))
    return svg("git push origin main · Most starred original repositories: " + names, 116, "".join(parts))


def main(login):
    token = os.environ.get("PROFILE_STATS_TOKEN")
    if not token:
        sys.exit("Set PROFILE_STATS_TOKEN to refresh counts for public and private repositories.")
    now = datetime.now(UTC)
    today = now.date()
    start = today - timedelta(days=364)
    total, levels = contribution_calendar(login, start, now, token)
    year = f"{start}..{today}"
    repos = list(original_repositories(token))
    counts = {
        "commits": search_count("commits", f"author:{login} author-date:{year}", token),
        "PRs": search_count("issues", f"author:{login} is:pr created:{year}", token),
        "issues": search_count("issues", f"author:{login} is:issue created:{year}", token),
        "stars": sum(r["stargazerCount"] for r in repos),
        "repos": len(repos),
    }
    title = f"{total:,} contributions · " + " · ".join(f"{n:,} {k}" for k, n in counts.items())
    activity = bars(counts) + waffle(language_shares(repos)) + calendar(levels, today, total)
    stats = svg(title, 434, activity, style=LANGUAGE_STYLE)
    Path("assets/github-stats.svg").write_text(stats, encoding="utf-8")
    Path("assets/askterm-release.svg").write_text(askterm_release(repos), encoding="utf-8")
    Path("assets/inzhir-footer.svg").write_text(footer(repos, total), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])

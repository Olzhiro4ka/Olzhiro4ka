import json
import os
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from math import log1p
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from profile_svg import heading, label, reveal, shortcut, svg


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
        heading(3, "activity", "$ gh api graphql", 29),
        label(21, 64, "past 365 days", 13, "sub"),
        label(402, 64, "log scale", 13, "sub", "end"),
    ]
    maximum = max(1, *counts.values())
    for i, (name, value) in enumerate(counts.items()):
        y = 93 + i * 26 + (30 if i >= 3 else 0)
        if i == 3:
            parts.append(label(21, y - 27, "current totals", 13, "sub"))
        size = max(1, round(21 * log1p(value) / log1p(maximum))) if value else 0
        parts.append(label(21, y, name, 15))
        parts.append(label(120, y, "[" + " " * size + "." * (21 - size) + "]", 15, "line"))
        if size:
            parts.append(
                reveal(
                    label(129, y, "#" * (size - 1) + ">", 15, "accent", bold=True), i * 0.08, 0.8, size
                )
            )
        parts.append(reveal(label(402, y, f"{value:,}", 16, "fg", "end", True), 0.45 + i * 0.08, 0.22, 6))
    return "".join(parts)


def languages(shares):
    parts = [
        label(446, 64, "repository languages", 13, "sub"),
        label(820, 64, "share by bytes", 13, "sub", "end"),
    ]
    if not shares:
        return "".join(parts) + label(446, 102, "No language data", color="sub")
    maximum = max(share for _, share in shares) or 1
    for i, (name, share) in enumerate(shares):
        y = 93 + i * 27
        name = name if len(name) <= 13 else name[:10] + "..."
        parts.append(label(446, y, name))
        length = max(1, round(16 * share / maximum)) if share else 0
        parts.append(label(586, y, " " * length + "." * (16 - length), 15, "line"))
        parts.append(
            reveal(label(586, y, "=" * length, 15, "accent", bold=True), i * 0.06, 0.66, max(1, length))
        )
        parts.append(reveal(label(820, y, f"{share:.1%}", 15, "fg", "end"), 0.45 + i * 0.06, 0.22, 6))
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
    parts = [heading(4, "streak", "365 days / public + private", 285)]
    for i, name in enumerate(("Mon", "Wed", "Fri")):
        parts.append(label(21, 353 + 32 * i, name, 12, "sub"))
    first = today - timedelta(days=364)
    offset = (first.weekday() + 1) % 7
    rows = [[] for _ in range(7)]
    for i in range(365):
        day = first + timedelta(days=i)
        week, weekday = divmod(i + offset, 7)
        x = 60 + week * 10.8
        if day.day == 1 and week < 52:
            parts.append(label(x, 314, day.strftime("%b"), 12, "sub"))
        level = levels.get(day, 0)
        record = best[1] and 0 <= (best[1] - day).days < best[0]
        glyph = "*" if record else ".:+#@"[level]
        color = "fg" if record else ("line", "low", "mid", "high", "peak")[level]
        rows[weekday].append(label(round(x, 1), 337 + 16 * weekday, glyph, 17, color, bold=True))
    for index, row in enumerate(rows):
        parts.append(reveal("".join(row), 0.06 * index, 1.1, 53))
    parts.extend(
        [
            label(60, 467, "less   . : + # @   more", 13, "sub"),
            label(624, 467, "*  longest streak", 13, "sub", "end"),
            label(657, 321, f"{total:,}", 23, "accent", bold=True),
            label(657, 339, "contributions", 13, "sub"),
        ]
    )
    for i, (name, (count, end)) in enumerate([("current", current), ("longest", best)]):
        y = 376 + i * 58
        dates = ""
        if end:
            start = end - timedelta(days=count - 1)
            dates = f"{start:%b %d} - {end:%b %d}"
        unit = "day" if count == 1 else "days"
        parts.append(label(657, y, f"{count} {unit}", 18, bold=True))
        parts.append(label(657, y + 18, name + " " + dates, 12, "sub"))
    return "".join(parts)


def askterm_release(repos):
    release = next((r["latestRelease"] for r in repos if r["name"] == "homebrew-askterm"), None)
    if release and not release["isDraft"] and not release["isPrerelease"]:
        tag = release["tagName"]
        if len(tag) <= 9:
            return shortcut(f"AskTerm {tag}")
    return shortcut("AskTerm releases")


def footer(repos, total):
    top = sorted(
        (r for r in repos if r["stargazerCount"]),
        key=lambda r: (-r["stargazerCount"], r["name"].casefold()),
    )[:3]
    names = "  ".join(f"{r['name']} *{r['stargazerCount']}" for r in top)
    caption = names if len(names) <= 68 else names[:65] + "..."
    parts = [
        label(21, 32, "$", 17, "accent", bold=True),
        reveal(label(42, 32, "git push origin main", 17, bold=True), 0, 0.55, 20),
        label(818, 32, caption, 13, "sub", "end"),
        label(21, 69, "[" + " " * 53 + "]", 16, "line"),
        reveal(label(31, 69, "=" * 52 + ">", 16, "accent", bold=True), 0.55, 1.15, 53),
        reveal(label(574, 69, "100%   Everything up-to-date", 14, "fg"), 1.7, 0.3, 28),
        reveal(
            label(21, 100, f"# {total:,} contributions in the last 365 days", 14, "sub"), 1.65, 0.6, 43
        ),
        '<g class="cursor">' + label(820, 100, "$ _", 16, "accent", "end", True) + "</g>",
    ]
    return svg("git push origin main / most starred original repositories: " + names, 122, "".join(parts))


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
    title = f"{total:,} contributions / " + " / ".join(f"{n:,} {k}" for k, n in counts.items())
    activity = bars(counts) + languages(language_shares(repos)) + calendar(levels, today, total)
    stats = svg(title, 489, activity)
    Path("assets/github-stats.svg").write_text(stats, encoding="utf-8")
    Path("assets/askterm-release.svg").write_text(askterm_release(repos), encoding="utf-8")
    Path("assets/inzhir-footer.svg").write_text(footer(repos, total), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])

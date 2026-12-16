import json
import os
import sys
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from html import escape
from math import log1p
from pathlib import Path
from unicodedata import east_asian_width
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


# Keep both projects visible even when one has a busy release week.
PR_PROJECTS = {"alesha-pro/llm.asm": "llm.asm", "Olzhiro4ka/homebrew-askterm": "AskTerm"}
PR_SUMMARIES = {
    ("llm.asm", 425): "Parallelize Q8 projections on macOS",
    ("llm.asm", 424): "Stream Qwen3 output from text prompts",
    ("llm.asm", 416): "Enable Q4 and prefill builds on Apple Silicon",
    ("AskTerm", 1): "Add offline Git tools and Qwen3 runtime options",
}
PR_COUNT = 4


def merged_prs(login):
    featured, others = [], []
    for repo in PR_PROJECTS:
        result = github(
            "/search/issues",
            q=f"is:pr is:public is:merged author:{login} repo:{repo}",
            sort="updated",
            per_page=30,
        )
        if result["incomplete_results"]:
            raise ValueError("Incomplete pull request search")
        rows = []
        for item in result["items"]:
            merged = item["pull_request"]["merged_at"]
            number = int(item["number"])
            if merged and item["html_url"] == f"https://github.com/{repo}/pull/{number}":
                rows.append((merged, repo, number, item["title"]))
        rows.sort(reverse=True)
        featured.extend(rows[:1])
        others.extend(rows[1:])
    picks = featured + sorted(others, reverse=True)[: PR_COUNT - len(featured)]
    return sorted(picks, reverse=True)


PR_GRAPH_STYLE = """
  .spark { opacity:0 }
  @media (prefers-reduced-motion:no-preference) {
    @keyframes pulse {
      0%, 19%, 100% { fill:var(--accent); transform:scale(1) }
      8% { fill:var(--peak); transform:scale(1.25); filter:drop-shadow(0 0 3px var(--accent)) }
      26% { filter:none }
    }
    @keyframes travel {
      0% { transform:translate(27px,-4px); opacity:var(--in) }
      8% { transform:translate(27px,14px); opacity:var(--in) }
      12% { transform:translate(var(--edge),21px); opacity:var(--out) }
      20% { transform:translate(var(--bend),32px) }
      26% { transform:translate(var(--edge),42px) }
      29% { transform:translate(27px,48px); opacity:var(--out) }
      30%, 100% { opacity:0 }
    }
    .node text {
      transform-box:fill-box; transform-origin:center;
      animation:pulse 5s ease-in-out var(--phase) infinite;
    }
    .spark {
      --edge:26px; --bend:26px; --in:1;
      fill:var(--peak); filter:drop-shadow(0 0 2px var(--accent));
      animation:travel 5s linear var(--phase) infinite;
    }
    .fork { --edge:31px; --bend:36px; --in:0 }
  }
"""


def pr_graph(index, last):
    # Each linked row is a separate image. Stagger the same five-second loop by one row.
    phase = 5 * (index / PR_COUNT - 1)
    star = label(21, 22, "*", 21, "accent", bold=True)
    graph = f'<g style="--phase:{phase}s;--out:{int(not last)}" aria-hidden="true">'
    graph += f'<g class="node">{star}</g>'
    if not last:
        graph += label(22, 31, "|\\", 13, "line") + label(22, 42, "|/", 13, "line")
        graph += '<circle class="spark fork" r="1.8"/>'
    return graph + '<circle class="spark" r="1.8"/></g>'


def pr_row(index, merged, repo, number, title):
    project = PR_PROJECTS[repo]
    summary = PR_SUMMARIES.get((project, number), " ".join(title.split()).removeprefix("arm64: "))
    # Leave space for the date even when a title contains full-width characters.
    width = 0
    for i, char in enumerate(summary):
        width += 2 if east_asian_width(char) in ("W", "F") else 1
        if width > 50:
            summary = summary[:i].rsplit(" ", 1)[0].rstrip() + "…"
            break
    date_label = datetime.fromisoformat(merged).strftime("%b %d")
    last = index == PR_COUNT - 1
    graph = pr_graph(index, last)
    text = (
        label(60, 21, project, 16, bold=True)
        + label(158, 21, f"#{number}", 15, "accent", bold=True)
        + label(225, 21, summary)
        + label(765, 21, date_label, 14, "sub", "end")
        + label(819, 21, "->", 15, "accent", "end", True)
    )
    caption = f"{project} #{number} · {summary} · merged {date_label}"
    content = graph + reveal(text, 0.18 * index, 0.7, 75)
    return svg(caption, 47 if last else 44, content, style=PR_GRAPH_STYLE), caption


def update_pr_log(login):
    try:
        rows = merged_prs(login)
        if len(rows) < PR_COUNT:
            raise ValueError("Not enough public merged pull requests to refresh the log")
    except (OSError, ValueError, KeyError) as error:
        print(f"::warning::Keeping previous PR log ({type(error).__name__})")
        return
    readme = Path("README.md")
    content = readme.read_text(encoding="utf-8")
    start, stop = "<!-- merged-prs -->", "<!-- /merged-prs -->"
    before, _, rest = content.partition(start)
    _, marker, after = rest.partition(stop)
    if not marker:
        raise ValueError("Missing PR log markers in README")
    header = heading(1, "merged PRs", "$ gh search prs --author @me --merged")
    Path("assets/about.svg").write_text(svg("Merged pull requests", 51, header), encoding="utf-8")
    links = ["<p>", '<img src="assets/about.svg" width="100%" align="top" alt="Merged pull requests">']
    for i, (merged, repo, number, title) in enumerate(rows):
        row, caption = pr_row(i, merged, repo, number, title)
        path = Path(f"assets/pr-{i + 1}.svg")
        path.write_text(row, encoding="utf-8")
        links.append(
            f'<a href="https://github.com/{repo}/pull/{number}">'
            f'<img src="{path}" width="100%" align="top" alt="{escape(caption)}"></a>'
        )
    section = "\n".join([start, *links, "</p>", stop])
    readme.write_text(before + section + after, encoding="utf-8")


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


def meter(x, y, symbols, start, duration):
    base = label(x, y, symbols, 15, "accent", bold=True)
    shine = label(x, y, symbols, 15, "peak", bold=True)
    overlay = f'<g class="shine" aria-hidden="true">{shine}</g>'
    return reveal(base + overlay, start, duration, len(symbols))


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
            parts.append(meter(129, y, "#" * (size - 1) + ">", i * 0.08, 0.8))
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
        if length:
            parts.append(meter(586, y, "=" * length, i * 0.06, 0.66))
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


CALENDAR_STYLE = """
  svg { --day0:#291b20; --day1:#76212c; --day2:#bc2933; --day3:#fb4842; --day4:#ff9983 }
  @media (prefers-color-scheme:light) {
    svg { --day0:#f1e6e3; --day1:#ffafa3; --day2:#fb6657; --day3:#d82d30; --day4:#8b1222 }
  }
  .record { stroke:var(--fg); stroke-width:1; stroke-dasharray:2 2 }
  .current { stroke:var(--fg); stroke-width:1.35 }
  .shine { opacity:0 }
  @media (prefers-reduced-motion:no-preference) {
    @keyframes ripple {
      0%, 15%, 100% { stroke-width:1.35; fill:var(--base) }
      7% { fill:var(--peak); stroke-width:2 }
    }
    .current { animation:ripple 7s ease-in-out var(--delay) infinite }
    @keyframes sweep {
      0% { clip-path:inset(0 100% 0 -18%); opacity:0 }
      4%, 19% { opacity:.9 }
      23%, 100% { clip-path:inset(0 -18% 0 100%); opacity:0 }
    }
    .shine {
      transform-box:fill-box;
      animation:sweep 7s linear calc(1.4s + var(--start)) infinite;
    }
  }
"""


def tile(x, y, intensity, attributes=""):
    return (
        f'<rect x="{x}" y="{y}" width="11" height="11" rx="2" fill="var(--day{intensity})"{attributes}/>'
    )


def streak_dates(count, end):
    if not end:
        return ""
    start = end - timedelta(days=count - 1)
    return f"{start:%b %d} - {end:%b %d}" if count > 1 else f"{end:%b %d}"


def calendar(levels, today, total):
    current, best = streaks(levels, today)
    first = today - timedelta(days=364)
    offset = (first.weekday() + 1) % 7
    parts = [heading(4, "streak", "365 days / public + private", 285)]
    cells = []
    active_days = 0
    for i in range(365):
        day = first + timedelta(days=i)
        week, weekday = divmod(i + offset, 7)
        x = 67 + week * 14
        if day.day == 1:
            parts.append(label(min(x, 782), 388, day.strftime("%b"), 13, "sub"))
        level = levels.get(day, 0)
        if level:
            active_days += 1
        attributes = ""
        if current[1] and 0 <= (current[1] - day).days < current[0]:
            index = current[0] - 1 - (current[1] - day).days
            delay = 3.3 + index * min(0.13, 2.4 / current[0])
            attributes = f' class="current" style="--delay:{delay:.3f}s;--base:var(--day{level})"'
        elif best[1] and 0 <= (best[1] - day).days < best[0]:
            attributes = ' class="record"'
        cells.append(tile(x, 401 + weekday * 14, level, attributes))

    def duration(count):
        return f"{count} day" if count == 1 else f"{count} days"

    count, end = current
    parts.append(label(21, 322, "current streak", 14, "sub"))
    if count and current == best:
        parts.append(label(153, 322, "[best]", 14, "accent"))
    elif best[0]:
        record = f"longest {duration(best[0])} / {streak_dates(*best)}"
        parts.append(tile(301, 515, 2, ' class="record"'))
        parts.append(label(324, 525, record, 13, "sub"))
    parts.append(label(21, 355, duration(count), 26, "accent", bold=True))
    parts.append(label(163, 353, streak_dates(count, end), 14, "sub"))
    parts.append(label(372, 322, "contributions", 14, "sub"))
    parts.append(label(372, 355, f"{total:,}", 26, bold=True))
    parts.append(label(602, 322, "active days", 14, "sub"))
    parts.append(label(602, 355, active_days, 26, bold=True))

    for index, name in enumerate(("Mon", "Wed", "Fri")):
        parts.append(label(21, 425 + 28 * index, name, 13, "sub"))
    parts.append(reveal("".join(cells), 0.1, 1.05, 53))
    parts.append(label(67, 525, f"{first:%b %d, %Y} - {today:%b %d, %Y}", 13, "sub"))
    parts.append(label(651, 525, "less", 13, "sub"))
    for level in range(5):
        parts.append(tile(692 + 14 * level, 515, level))
    parts.append(label(806, 525, "more", 13, "sub", "end"))
    return "".join(parts)


def askterm_release(repos):
    release = next((r["latestRelease"] for r in repos if r["name"] == "homebrew-askterm"), None)
    if release and not release["isDraft"] and not release["isPrerelease"]:
        tag = release["tagName"]
        if len(tag) <= 9:
            return shortcut(f"AskTerm {tag}")
    return shortcut("AskTerm releases")


# The cat stays in the gap between the contribution count and the shell prompt.
FOOTER_STYLE = """
  .chase { display:none }
  @media (prefers-reduced-motion:no-preference) {
    .chase { display:inline; --lap:14s }
    @keyframes run {
      0%, 10%, 96%, 100% { transform:translateX(0) }
      26%, 30% { transform:translateX(102px) }
      44%, 59% { transform:translateX(252px) }
      75%, 81% { transform:translateX(153px) }
    }
    @keyframes target {
      0%, 4%, 100% { transform:translate(0,0) }
      15%, 25% { transform:translate(105px,-6px) }
      35%, 44% { transform:translate(253px,0) }
      47% { transform:translate(242px,-32px) }
      49% { transform:translate(203px,-34px) }
      51% { transform:translate(165px,-32px) }
      54% { transform:translate(162px,0) }
      66%, 73% { transform:translate(42px,-6px) }
      86%, 92% { transform:translate(-96px,0) }
      94% { transform:translate(-86px,-32px) }
      96% { transform:translate(-49px,-34px) }
      98% { transform:translate(-10px,-32px) }
    }
    @keyframes bounce { 50% { transform:translateY(-3px) } }
    @keyframes look { 0%, 96%, 100% { transform:translateX(2px) } 49%, 94% { transform:translateX(-2px) } }
    .cat { animation:run var(--lap) ease-in-out infinite }
    .eyes { animation:look var(--lap) step-end infinite }
    .ears { animation:bounce 1s steps(3) infinite }
    .laser { animation:target var(--lap) ease-in-out infinite }
  }
"""


def cat_chase():
    head = label(-21, 0, "/\\_/\\", 14, "sub")
    head += label(-30, 13, "(     )", 14, "sub")
    head += '<g class="eyes">' + label(-13, 13, "o.o", 14, "accent", bold=True) + "</g>"
    cat = '<g class="ears">' + head + "</g>" + label(-21, 26, "> ^ <", 14, "sub")
    return (
        '<g class="chase" transform="translate(473 98)" aria-hidden="true">'
        '<g class="cat">'
        + cat
        + '</g><g class="laser">'
        + label(44, 20, "*", 17, "accent", bold=True)
        + "</g></g>"
    )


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
        cat_chase(),
        '<g class="cursor">' + label(820, 100, "$ _", 16, "accent", "end", True) + "</g>",
    ]
    return svg(
        "git push origin main / most starred original repositories: " + names,
        137,
        "".join(parts),
        style=FOOTER_STYLE,
    )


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
    stats = svg(title, 545, activity, style=CALENDAR_STYLE)
    update_pr_log(login)
    Path("assets/github-stats.svg").write_text(stats, encoding="utf-8")
    Path("assets/askterm-release.svg").write_text(askterm_release(repos), encoding="utf-8")
    Path("assets/inzhir-footer.svg").write_text(footer(repos, total), encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])

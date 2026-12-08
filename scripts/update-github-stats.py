import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from html import escape
from pathlib import Path
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen


def github(path, *, token=None, body=None, **params):
    headers = {"Accept": "application/vnd.github+json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if body is not None:
        headers["Content-Type"] = "application/json"
    query = "?" + urlencode(params) if params else ""
    data = json.dumps(body).encode() if body is not None else None
    with urlopen(Request(f"https://api.github.com{path}{query}", data=data, headers=headers), timeout=30) as response:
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
    scale = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2, "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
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


def original_repositories(login):
    page = 1
    while True:
        batch = github(f"/users/{quote(login, safe='')}/repos", per_page=100, page=page)
        yield from (repo for repo in batch if not repo["fork"])
        if len(batch) < 100:
            return
        page += 1


def svg(title, height, content):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="760" height="{height}" viewBox="0 0 760 {height}">
  <title>{escape(title)}</title>
  <rect x="1" y="1" width="758" height="{height - 2}" rx="15" fill="#111b2d" stroke="#425975" stroke-width="2"/>
  <g font-family="monospace">
{content}
  </g>
</svg>
"""


def activity_card(levels, latest, total, commits, pull_requests):
    day = latest if levels.get(latest, 0) else latest - timedelta(days=1)
    streak = 0
    while levels.get(day, 0) > 0:
        streak += 1
        day -= timedelta(days=1)

    colors = ["#26374f", "#295f9e", "#337fd1", "#59b5f9", "#a4e7ff"]
    first = latest - timedelta(days=77 + (latest.weekday() + 1) % 7)
    squares = []
    for offset in range((latest - first).days + 1):
        day = first + timedelta(days=offset)
        color = colors[levels.get(day, 0)]
        week, weekday = divmod(offset, 7)
        squares.append(
            f'    <rect x="{495 + week * 19}" y="{65 + weekday * 19}" width="15" height="15" rx="3" fill="{color}"/>'
        )
    heatmap = "\n".join(squares)

    return svg(
        f"{total:,} contributions, {commits:,} commits, {pull_requests:,} pull requests, {streak:,}-day streak",
        243,
        f"""    <path d="M458 26v191" stroke="#425975"/>
    <text x="32" y="42" fill="#e1edfc" font-size="17">Past 365 days</text>
    <text x="495" y="42" fill="#e1edfc" font-size="17">Last 12 weeks</text>
    <g fill="#f8fbff" font-size="32" font-weight="bold">
      <text x="32" y="103" fill="#a4e7ff">{total:,}</text>
      <text x="235" y="103">{commits:,}</text>
      <text x="32" y="185">{pull_requests:,}</text>
      <text x="235" y="185">{streak:,}d</text>
    </g>
    <g fill="#c5d5ec" font-size="17">
      <text x="32" y="127">Contributions</text>
      <text x="235" y="127">Commits</text>
      <text x="32" y="209">Opened PRs</text>
      <text x="235" y="209">Current streak</text>
    </g>
{heatmap}""",
    )


def stars_card(repositories):
    starred = sorted(
        (repo for repo in repositories if repo["stargazers_count"]),
        key=lambda repo: (-repo["stargazers_count"], repo["name"].casefold()),
    )
    total = sum(repo["stargazers_count"] for repo in starred)
    rows = []
    for index, repo in enumerate(starred[:3]):
        name = repo["name"]
        label = name if len(name) <= 35 else name[:32] + "..."
        y = 52 + index * 30
        rows.append(
            f'    <text x="336" y="{y}" fill="#f8fbff" font-size="18">{escape(label)}</text>\n'
            f'    <text x="720" y="{y}" fill="#ffd47c" font-size="18" text-anchor="end">{repo["stargazers_count"]:,}</text>'
        )
    listing = "\n".join(rows)
    height = max(111, 51 + 30 * len(rows))
    star_label = "star" if total == 1 else "stars"
    return svg(
        f"{total:,} {star_label} earned across original public repositories",
        height,
        f"""    <path d="M303 23v{height - 46}" stroke="#425975"/>
    <text x="32" y="44" fill="#e1edfc" font-size="17">Stars earned</text>
    <text x="32" y="81" fill="#ffd47c" font-size="31" font-weight="bold">* {total:,}</text>
{listing}""",
    )


def main(login):
    token = os.environ.get("PROFILE_STATS_TOKEN")
    if not token:
        sys.exit("Set PROFILE_STATS_TOKEN to refresh counts for public and private repositories.")
    now = datetime.now(timezone.utc)
    today = now.date()
    start = today - timedelta(days=364)
    total, levels = contribution_calendar(login, start, now, token)
    year = f"{start}..{today}"
    commits = search_count("commits", f"author:{login} author-date:{year}", token)
    pull_requests = search_count("issues", f"author:{login} is:pr created:{year}", token)
    activity = activity_card(levels, today, total, commits, pull_requests)
    stars = stars_card(original_repositories(login))
    Path("assets/github-stats.svg").write_text(activity, encoding="utf-8")
    Path("assets/inzhir-footer.svg").write_text(stars, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])

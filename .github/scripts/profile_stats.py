"""Generate the profile's repository-hosted activity tracker."""
import calendar
from datetime import date, timedelta
import json
import os
from pathlib import Path
import urllib.request

QUERY = """
query ($login: String!) {
  user(login: $login) {
    contributionsCollection {
      totalCommitContributions
      totalPullRequestContributions
      totalIssueContributions
      totalPullRequestReviewContributions
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays { date contributionCount contributionLevel }
        }
      }
    }
  }
}
"""

COLORS = {
    "NONE": "#202d43",
    "FIRST_QUARTILE": "#1e40af",
    "SECOND_QUARTILE": "#2563eb",
    "THIRD_QUARTILE": "#60a5fa",
    "FOURTH_QUARTILE": "#bfdbfe",
}

START = "<!-- ACTIVITY:START -->"
END = "<!-- ACTIVITY:END -->"


def fetch_activity(login):
    request = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": QUERY, "variables": {"login": login}}).encode(),
        headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}",
                 "Content-Type": "application/json", "User-Agent": "profile-activity"},
    )
    with urllib.request.urlopen(request, timeout=45) as response:
        result = json.load(response)
    if result.get("errors"):
        raise RuntimeError(json.dumps(result["errors"]))
    return result["data"]["user"]["contributionsCollection"]


def stats_for(weeks):
    days = sorted((day for week in weeks for day in week["contributionDays"]), key=lambda d: d["date"])
    current = running = longest = active = 0
    previous = None
    for day in days:
        value = date.fromisoformat(day["date"])
        if day["contributionCount"]:
            active += 1
            running = running + 1 if previous == value - timedelta(days=1) else 1
            longest = max(longest, running)
        else:
            running = 0
        previous = value
    cursor = len(days) - 1
    if cursor >= 0 and days[cursor]["contributionCount"] == 0:
        cursor -= 1
    while cursor >= 0 and days[cursor]["contributionCount"]:
        current += 1
        if cursor and date.fromisoformat(days[cursor]["date"]) - date.fromisoformat(days[cursor - 1]["date"]) != timedelta(days=1):
            break
        cursor -= 1
    return active, current, longest


def render_card(activity):
    info = activity["contributionCalendar"]
    weeks = info["weeks"]
    active, current, longest = stats_for(weeks)
    total = info["totalContributions"]
    metrics = [(f"{total:,}", "Contributions"), (f"{active:,}", "Active days"),
               (f"{current}d", "Current streak"), (f"{longest}d", "Longest streak")]
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="800" height="254" viewBox="0 0 800 254">',
        f'<title>GitHub activity over the past year: {total:,} public contributions</title>',
        '<rect x="1" y="1" width="798" height="252" rx="14" fill="#101c31" stroke="#345784" stroke-width="2"/>',
        '<rect x="23" y="20" width="4" height="16" rx="2" fill="#60a5fa"/>',
        '<g font-family="Segoe UI, system-ui, sans-serif">',
        '<text x="37" y="32" font-size="13" font-weight="600" fill="#93c5fd">PUBLIC CONTRIBUTION TRACKER</text>',
        '<text x="775" y="32" font-size="11" text-anchor="end" fill="#b4c5df">Rolling 12 months</text>',
    ]
    for index, (number, label) in enumerate(metrics):
        x = 24 + index * 188
        parts.extend([
            f'<rect x="{x}" y="45" width="176" height="65" rx="8" fill="#172a48"/>',
            f'<text x="{x + 13}" y="77" font-size="24" font-weight="700" fill="#f3f7ff">{number}</text>',
            f'<text x="{x + 13}" y="96" font-size="12" fill="#b9ccea">{label}</text>',
        ])

    step = min(13.2, 711 / max(len(weeks), 1))
    start_x, start_y = 45, 136
    last_label = -10
    for col, week in enumerate(weeks):
        for day in week["contributionDays"]:
            day_date = date.fromisoformat(day["date"])
            weekday = (day_date.weekday() + 1) % 7
            x, y = start_x + col * step, start_y + weekday * 12
            color = COLORS[day["contributionLevel"]]
            parts.append(f'<rect x="{x:.1f}" y="{y}" width="{min(10.3,step-2):.1f}" height="10.3" rx="2" fill="{color}"><title>{day_date}: {day["contributionCount"]} contributions</title></rect>')
            if day_date.day <= 7 and weekday == 0 and col - last_label >= 3 and x < 742:
                parts.append(f'<text x="{x:.1f}" y="130" font-size="10" fill="#b4c5df">{calendar.month_abbr[day_date.month]}</text>')
                last_label = col
    for label, row in (("Mon", 1), ("Wed", 3), ("Fri", 5)):
        parts.append(f'<text x="17" y="{start_y+row*12+8}" font-size="9" fill="#b4c5df">{label}</text>')
    parts.append('<text x="24" y="238" font-size="11" fill="#b4c5df">Public activity · GitHub contribution calendar</text>')
    parts.append('<text x="646" y="238" font-size="10" fill="#b4c5df">Less</text>')
    for i, color in enumerate(COLORS.values()):
        parts.append(f'<rect x="{674+i*13}" y="229" width="10" height="10" rx="2" fill="{color}"/>')
    parts.append('<text x="744" y="238" font-size="10" fill="#b4c5df">More</text>')
    parts.append('</g></svg>')
    return "\n".join(parts) + "\n", active, current, longest


def update_profile(activity):
    readme = Path("README.md")
    content = readme.read_text(encoding="utf-8")
    if content.count(START) != 1 or content.count(END) != 1:
        raise RuntimeError("README must contain the activity marker pair.")
    before, rest = content.split(START)
    _, after = rest.split(END)
    svg, active, current, longest = render_card(activity)
    total = activity["contributionCalendar"]["totalContributions"]
    if "totalCommitContributions" in activity:
        detail = (
            f'<p align="center"><sub>Public activity · {activity["totalCommitContributions"]:,} commits · '
            f'{activity["totalPullRequestContributions"]:,} PRs opened · '
            f'{activity["totalIssueContributions"]:,} issues · '
            f'{activity["totalPullRequestReviewContributions"]:,} reviews</sub></p>\n'
        )
    else:
        detail = '<p align="center"><sub>Activity snapshot · 20 Dec 2026</sub></p>\n'
    replacement = (
        f'{START}\n<p align="center"><a href="https://github.com/HarshaNaidu11">'
        f'<img width="100%" src="./assets/github-activity.svg" alt="{total:,} public contributions, '
        f'{active} active days, {current}-day current streak, {longest}-day longest streak" /></a></p>\n'
        + detail + END
    )
    target = Path("assets/github-activity.svg")
    target.parent.mkdir(exist_ok=True)
    target.write_text(svg, encoding="utf-8", newline="\n")
    readme.write_text(before + replacement + after, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    update_profile(fetch_activity(os.environ["PROFILE_LOGIN"]))

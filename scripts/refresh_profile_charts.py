"""Refresh the profile SVGs using the data visible on GitHub's public profile."""

from collections import Counter
from datetime import date, timedelta
from html import escape, unescape
from pathlib import Path
import re
from urllib.request import Request, urlopen
from xml.etree import ElementTree

PROFILE = "https://github.com/mjdelima"
ASSETS = Path(__file__).resolve().parents[1] / "assets" / "analytics"
INK, MUTED, MINT = "#f1f5f9", "#b2c3d3", "#6ee7b7"
SHADES = ("#263549", "#13594a", "#187a60", "#299c76", MINT)


def fetch(url):
    request = Request(url, headers={"Accept-Language": "en", "User-Agent": "mjdelima-profile-charts"})
    with urlopen(request, timeout=25) as response:
        return response.read().decode("utf-8")


def contribution_days():
    html = fetch("https://github.com/users/mjdelima/contributions")
    headline = re.search(
        r'id="js-contribution-activity-description"[^>]*>\s*([\d,]+)\s+contributions?\s+in the last year',
        html,
    )
    cells = re.findall(
        r'<td\b[^>]*\bdata-date="(\d{4}-\d{2}-\d{2})"[^>]*\bdata-level="([0-4])"[^>]*>'
        r'</td>\s*<tool-tip\b[^>]*>\s*(No|[\d,]+) contributions? on ',
        html,
    )
    days = {
        date.fromisoformat(day): (int(level), int(count.replace(",", "")) if count != "No" else 0)
        for day, level, count in cells
    }
    if (
        not headline
        or not 365 <= len(days) <= 372
        or len(days) != len(cells)
        or len(days) != (max(days) - min(days)).days + 1
        or sum(count for _, count in days.values()) != int(headline[1].replace(",", ""))
    ):
        raise ValueError("GitHub returned an incomplete or unexpected contribution calendar.")
    return days


def primary_languages():
    counts = Counter()
    seen = set()
    for page in range(1, 101):
        html = fetch(f"{PROFILE}?tab=repositories&type=source&page={page}")
        if 'id="user-repositories-list"' not in html:
            raise ValueError("GitHub returned an unexpected repository listing.")
        repos = re.findall(r'<a href="(/mjdelima/[^"]+)" itemprop="name codeRepository"', html)
        languages = re.findall(r'itemprop="programmingLanguage">([^<]+)<', html)
        if (page == 1 and not repos) or len(languages) > len(repos) or seen.intersection(repos):
            raise ValueError("GitHub returned an incomplete or repeated repository page.")
        seen.update(repos)
        counts.update(unescape(language) for language in languages)
        if not re.search(r'>\s*Next\s*</a>', html):
            return counts
    raise ValueError("GitHub repository listing exceeded the pagination limit.")


def label(x, y, value, size=14, color=INK, weight=400, anchor="start"):
    return (
        f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" font-weight="{weight}" '
        f'text-anchor="{anchor}">{escape(str(value))}</text>'
    )


def rect(x, y, width, height, fill, radius=0):
    return f'<rect x="{x}" y="{y}" width="{width}" height="{height}" rx="{radius}" fill="{fill}"/>'


def svg(title, description, height, elements):
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="760" height="{height}" viewBox="0 0 760 {height}" role="img" aria-labelledby="title desc">',
        f'<title id="title">{escape(title)}</title>',
        f'<desc id="desc">{escape(description)}</desc>',
        f'<rect x="0.5" y="0.5" width="759" height="{height - 1}" rx="16" fill="#101c2d" stroke="#35455a"/>',
        '<g font-family="DejaVu Sans, Arial, sans-serif">',
        *elements,
        "</g>",
        "</svg>",
        "",
    ])


def heatmap(days):
    start, end = min(days), max(days)
    origin = start - timedelta(days=(start.weekday() + 1) % 7)
    total = sum(count for _, count in days.values())
    active = sum(count > 0 for _, count in days.values())
    summary = f"{total:,} contributions  ·  {active:,} active days"
    end_label = f"{end:%b} {end.day}, {end.year}"
    elements = [
        label(24, 36, "GitHub contributions", 22, weight=700),
        label(24, 62, summary, 15, MINT, 700),
        label(736, 36, f"Year ending {end_label}", 13, MUTED, anchor="end"),
    ]
    for row, day_label in [(1, "Mon"), (3, "Wed"), (5, "Fri")]:
        elements.append(label(22, 115 + row * 13, day_label, 10, MUTED))
    last_month_x = -100
    for day, (level, _) in sorted(days.items()):
        col, row = divmod((day - origin).days, 7)
        x = 50 + col * 13
        if day.day == 1 and last_month_x + 40 <= x <= 713:
            elements.append(label(x, 94, day.strftime("%b"), 11, MUTED))
            last_month_x = x
        elements.append(rect(x, 106 + row * 13, 10, 10, SHADES[level], 2))
    elements.append(label(592, 221, "Less", 11, MUTED))
    for index, color in enumerate(SHADES):
        elements.append(rect(624 + index * 14, 212, 10, 10, color, 2))
    elements.append(label(698, 221, "More", 11, MUTED))
    return svg("GitHub contribution heatmap", f"{summary} in the year ending {end_label}. Each square is a day.", 240, elements)


def language_chart(counts):
    ranked = sorted(counts.items(), key=lambda entry: (-entry[1], entry[0]))
    elements = [
        label(24, 36, "Languages used", 22, weight=700),
        label(24, 62, "Primary language per public, non-fork repository", 14, MUTED),
    ]
    for index, (language, count) in enumerate(ranked):
        y = 88 + index * 29
        elements.extend([
            label(24, y + 12, language, 14),
            rect(200, y, 496, 15, SHADES[0], 5),
            rect(200, y, round(496 * count / ranked[0][1]), 15, MINT if index == 0 else "#3d9e89", 5),
            label(736, y + 12, count, 14, weight=700, anchor="end"),
        ])
    if not ranked:
        elements.append(label(24, 102, "No primary languages reported for public repositories.", 14, MUTED))
    description = ", ".join(f"{language}: {count}" for language, count in ranked)
    return svg("Primary languages in public repositories", description, 104 + max(1, len(ranked)) * 29, elements)


def main():
    charts = {
        "contributions.svg": heatmap(contribution_days()),
        "languages.svg": language_chart(primary_languages()),
    }
    for markup in charts.values():
        ElementTree.fromstring(markup)
    for name, markup in charts.items():
        (ASSETS / name).write_text(markup, encoding="utf-8")


if __name__ == "__main__":
    main()

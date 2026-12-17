"""Refresh the organization profile from TechNexion's Yocto release index."""
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

INDEX = "https://developer.technexion.com/docs/category/release-notes"
PREFIX = "https://developer.technexion.com/docs/embedded-software/linux/yocto/release-notes/"
START = "<!-- yocto-releases:start -->"
END = "<!-- yocto-releases:end -->"
TITLE = re.compile(
    r"Yocto (\d+\.\d+) \(([A-Za-z0-9 -]+)\) (\d{4})Q([1-4])"
    r"(?: R(\d+))? Release Notes(?: (?:for )?([A-Za-z0-9 ()-]+))?"
)


class ReleaseIndex(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = None
        self.rows = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            url = urljoin(INDEX, attrs.get("href") or "")
            self.link = url if re.fullmatch(re.escape(PREFIX) + r"[a-zA-Z0-9_-]+/?", url) else None
        if self.link and self.link not in self.rows:
            match = TITLE.fullmatch(attrs.get("title") or "")
            if match:
                version, name, year, quarter, revision, platform = match.groups()
                key = (year, quarter, tuple(map(int, version.split("."))), int(revision or 1))
                label = f"{year} Q{quarter}" + (f" R{revision}" if revision else "")
                target = f" · {platform}" if platform else ""
                row = f"| {label} | {version} ({name}){target} | [Release notes]({self.link}) |"
                self.rows[self.link] = (key, row)

    def handle_endtag(self, tag):
        if tag == "a":
            self.link = None


def table(rows):
    return "\n".join(["| Quarter | Yocto version | Documentation |", "| :--- | :--- | :--- |", *rows])


def badges(keys):
    year, quarter = keys[0][:2]
    first_year = keys[-1][0]
    versions = [key[2] for key in keys]
    # TechNexion adopted Sumo before the public release notes began.
    low = "2.5"
    high = ".".join(map(str, max(versions)))
    items = [
        ("BSP Release Notes", f"{first_year}-{year}", "2ea44f"),
        ("Yocto", f"{low} to {high}", "0078D4"),
        ("Release", f"{year} Q{quarter}", "orange"),
    ]
    images = []
    for label, value, color in items:
        slug = f"{label}-{value.replace('-', '--')}-{color}".replace(" ", "_")
        images.append(f"![{label} {value}](https://img.shields.io/badge/{slug}?style=for-the-badge)")
    return "\n".join(images)


def refresh(original, html):
    if original.count(START) != 1 or original.count(END) != 1:
        raise ValueError("Expected one pair of Yocto release markers")
    before, remainder = original.split(START)
    old, after = remainder.split(END)
    index = ReleaseIndex()
    index.feed(html)
    previous = set(re.findall(re.escape(PREFIX) + r"[^)]+", old))
    if len(index.rows) < 5 or previous.difference(index.rows):
        raise ValueError("Incomplete release index. Check the portal before removing historical links.")
    keys, rows = zip(*sorted(index.rows.values(), reverse=True))
    header, body = before.split("\n\n", 1)
    if not header.startswith("![BSP Release Notes ") or header.count("img.shields.io/badge/") != 3:
        raise ValueError("Expected three Yocto badges at the top of the profile")
    before = badges(keys) + "\n\n" + body
    section = [START, table(rows[:5])]
    if rows[5:]:
        section.extend(["<details>\n<summary>Earlier Yocto releases</summary>",
                        table(rows[5:]), "</details>"])
    section.append(END)
    return before + "\n\n".join(section) + after


if __name__ == "__main__":
    profile = Path("profile/README.md")
    with urlopen(INDEX, timeout=30) as response:
        updated = refresh(profile.read_text(), response.read().decode())
    profile.write_text(updated)

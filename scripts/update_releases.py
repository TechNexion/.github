"""Refresh the organization profile from TechNexion's Yocto and Debian release indexes."""
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin
from urllib.request import urlopen

INDEX = "https://developer.technexion.com/docs/category/release-notes"
PREFIX = "https://developer.technexion.com/docs/embedded-software/linux/yocto/release-notes/"
DEBIAN = "https://developer.technexion.com/docs/embedded-software/linux/debian"
DEBIAN_PREFIX = DEBIAN + "/release-notes/"
START = "<!-- yocto-releases:start -->"
END = "<!-- yocto-releases:end -->"
TITLE = re.compile(
    r"(?:Yocto|Debian) (\d+(?:\.\d+)?) \(([A-Za-z0-9 -]+)\) (\d{4})Q([1-4])"
    r"(?: R(\d+))? Release Notes(?: (?:for )?([A-Za-z0-9 ()-]+))?"
)


class ReleaseIndex(HTMLParser):
    def __init__(self, prefix):
        self.prefix = prefix
        super().__init__()
        self.link = None
        self.rows = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            url = urljoin(self.prefix, attrs.get("href") or "")
            self.link = url if re.fullmatch(re.escape(self.prefix) + r"[a-zA-Z0-9_-]+/?", url) else None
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


def table(rows, system):
    return "\n".join([f"| Quarter | {system} version | Documentation |", "| :--- | :--- | :--- |", *rows])


def version_text(version):
    return ".".join(map(str, version))


def badges(yocto, debian):
    latest, url = max(debian[0], yocto[0], key=lambda release: release[0][:2])
    year, quarter = latest[:2]
    first_year = min(yocto[-1][0][0], debian[-1][0][0])
    yocto_high = version_text(max(key[2] for key, _ in yocto))
    versions = [key[2] for key, _ in debian]
    debian_range = f"{version_text(min(versions))} to {version_text(max(versions))}"
    # TechNexion adopted Sumo before the public release notes began.
    items = [
        ("BSP Release Notes", f"{first_year}-{year}", "2ea44f", "#long-term-software-maintenance"),
        ("Yocto", f"2.5 to {yocto_high}", "0078D4", INDEX),
        ("Debian", debian_range, "A81D33", DEBIAN),
        ("Latest Release", f"{year} Q{quarter}", "orange", url),
    ]
    images = []
    for label, value, color, target in items:
        slug = f"{label}-{value.replace('-', '--')}-{color}".replace(" ", "_")
        image = f"![{label} {value}](https://img.shields.io/badge/{slug}?style=for-the-badge)"
        images.append(f"[{image}]({target})")
    return "\n".join(images)


def refresh_table(original, html, system):
    prefix = {"Yocto": PREFIX, "Debian": DEBIAN_PREFIX}[system]
    start = START.replace("yocto", system.lower())
    end = END.replace("yocto", system.lower())
    if original.count(start) != 1 or original.count(end) != 1:
        raise ValueError(f"Expected one pair of {system} release markers")
    before, remainder = original.split(start)
    old, after = remainder.split(end)
    index = ReleaseIndex(prefix)
    index.feed(html)
    previous = set(re.findall(re.escape(prefix) + r"[^)]+", old))
    if len(index.rows) < 5 or previous.difference(index.rows):
        raise ValueError(f"Incomplete {system} release index. Check the portal before removing historical links.")
    releases = sorted(((key, url) for url, (key, _) in index.rows.items()), reverse=True)
    rows = [index.rows[url][1] for _, url in releases]
    section = [start, table(rows[:5], system)]
    if rows[5:]:
        section.extend([f"<details>\n<summary>Earlier {system} releases</summary>",
                        table(rows[5:], system), "</details>"])
    section.append(end)
    return before + "\n\n".join(section) + after, releases


def refresh(original, yocto_html, debian_html):
    header, body = original.split("\n\n", 1)
    if not header.startswith("[![BSP Release Notes ") or header.count("img.shields.io/badge/") != 4:
        raise ValueError("Expected four release badges at the top of the profile")
    body, yocto = refresh_table(body, yocto_html, "Yocto")
    body, debian = refresh_table(body, debian_html, "Debian")
    return badges(yocto, debian) + "\n\n" + body


def fetch(url):
    with urlopen(url, timeout=30) as response:
        return response.read().decode()


def debian_notes_url(landing):
    # The Debian landing page links to the latest article, whose sidebar lists all releases.
    match = re.search(r'href="(/docs/embedded-software/linux/debian/release-notes/[a-zA-Z0-9_-]+/?)"', landing)
    if not match:
        raise ValueError("Missing Debian release notes link")
    return urljoin(DEBIAN, match[1])


if __name__ == "__main__":
    profile = Path("profile/README.md")
    notes = fetch(debian_notes_url(fetch(DEBIAN)))
    profile.write_text(refresh(profile.read_text(), fetch(INDEX), notes))

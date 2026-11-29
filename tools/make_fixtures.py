"""Download the offline test fixtures once.

Run:  uv run python tools/make_fixtures.py [--dest test/fixtures]

Tests never touch the network; they read the files written here. This script is
the one place that is allowed to hit the sites.

The names below are the names the test modules import, and they are picked by
feed-item index, so they follow whatever a site has on its front page today. A
test that pins such a page - its URL, its headings - is updated together with
the refreshed fixture.
"""

from __future__ import annotations

import argparse
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urljoin

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bs4 import BeautifulSoup  # noqa: E402

from src.fetcher import FetchError, Fetcher  # noqa: E402
from src.rss_reader import ATOM  # noqa: E402
from src.scraper import HTML_PARSER  # noqa: E402
from src.scrapers import scraper_class  # noqa: E402

DEFAULT_FIXTURES = ROOT / "test" / "fixtures"

FEEDS = {
    "tagesschau": "https://www.tagesschau.de/infoservices/alle-meldungen-100~rss2.xml",
    "ndr": "https://www.ndr.de/nachrichten/niedersachsen/index~rss2.xml",
    "computerbase": "https://www.computerbase.de/rss/news.xml",
    "the_guardian": "https://www.theguardian.com/world/rss",
}
# Which feed items become article fixtures, spread over the feed on purpose:
# index 0 is a short news item, the higher indexes are long tests with subheads,
# figures, tables and embedded boxes.
ITEMS = {
    "tagesschau": (0, 2),
    "ndr": (0, 2),
    "computerbase": (1, 8),
    "the_guardian": (0, 7, 18),
}
# How far into a feed to look for an article that is split over several pages.
SCAN_FOR_SPLIT_ARTICLES = 40


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Download the offline test fixtures.")
    parser.add_argument("--dest", type=Path, default=DEFAULT_FIXTURES,
                        help="where to write the fixtures (default: test/fixtures)")
    parser.add_argument("--only", nargs="*", default=(),
                        help="just these feeds, e.g. --only the_guardian")
    args = parser.parse_args(argv)
    dest: Path = args.dest
    dest.mkdir(parents=True, exist_ok=True)
    fetcher = Fetcher()

    for name, feed_url in FEEDS.items():
        if args.only and name not in args.only:
            continue
        try:
            payload = fetcher.get(feed_url)
        except FetchError as error:
            print(f"SKIP  {name}: {error}")
            continue
        (dest / f"{name}_feed.xml").write_bytes(payload)
        print(f"feed  {name}_feed.xml  {len(payload):>7d} bytes  {feed_url}")

        # Straight from the feed, so link, title and date of the page match.
        links = feed_links(payload)
        for index in ITEMS[name]:
            if index < len(links) and links[index]:
                _save_page(fetcher, dest / f"{name}_article_{index}.html", links[index])
        _save_split_article(fetcher, dest, name, links[:SCAN_FOR_SPLIT_ARTICLES])
    return 0


def feed_links(payload: bytes) -> list[str]:
    """The item links of an RSS 2.0 or Atom feed, in feed order."""
    root = ET.fromstring(payload)
    entries = root.findall(f".//{ATOM}entry") or root.findall(".//item")
    links: list[str] = []
    for entry in entries:
        atom_link = entry.find(f"{ATOM}link")
        if atom_link is not None:
            href = str(atom_link.get("href") or "")
        else:
            href = entry.findtext("link") or ""
        links.append(href.strip())
    return links


def _save_page(fetcher: Fetcher, target: Path, url: str) -> None:
    try:
        page = fetcher.get(url)
    except FetchError as error:
        print(f"  fail {url}\n       {error}")
        return
    target.write_bytes(page)
    print(f"page  {target.name}  {len(page):>7d} bytes  {url}")


def _save_split_article(fetcher: Fetcher, dest: Path, name: str, links: list[str]) -> None:
    """Store one split article as a pair, for the sites that page their articles.

    The first feed item whose page carries a next-page link is taken, together
    with the page it points at.
    """
    scraper = scraper_class(name)
    selector = getattr(scraper, "next_page_selector", "") if scraper is not None else ""
    if not selector:
        return
    for link in links:
        if not link:
            continue
        try:
            page = fetcher.get(link)
        except FetchError:
            continue
        follow = BeautifulSoup(page, HTML_PARSER).select_one(selector)
        href = str(follow.get("href") or "") if follow is not None else ""
        if not href:
            continue
        next_url = urljoin(link, href)
        try:
            second = fetcher.get(next_url)
        except FetchError as error:
            print(f"  split article found ({link}), but its second page failed: {error}")
            return
        (dest / f"{name}_multipage_0.html").write_bytes(page)
        (dest / f"{name}_multipage_1.html").write_bytes(second)
        print(f"split {name}_multipage_0.html {len(page):>7d} bytes  {link}")
        print(f"      {name}_multipage_1.html {len(second):>7d} bytes  {next_url}")
        return


if __name__ == "__main__":
    sys.exit(main())

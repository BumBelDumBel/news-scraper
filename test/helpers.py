"""Reusable offline test doubles and factories (no network, ever)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from src.fetcher import FetchError, Fetcher
from src.rss_reader import ArticleRef, FeedSource

FIXTURE_DIR = Path(__file__).parent / "fixtures"

#: CET, the offset both tagesschau.de and ndr.de state in the November fixtures.
CET = timezone(timedelta(hours=1))


def fixture_bytes(name: str) -> bytes:
    return (FIXTURE_DIR / name).read_bytes()


def fixture_text(name: str) -> str:
    return (FIXTURE_DIR / name).read_text(encoding="utf-8")


class StubFetcher(Fetcher):
    """Serves prepared bytes per URL; unknown or failing URLs raise FetchError."""

    def __init__(self, pages: dict[str, bytes] | None = None,
                 failing: tuple[str, ...] = ()) -> None:
        super().__init__(retries=0)
        self._pages = dict(pages or {})
        self._failing = set(failing)
        self.requested: list[str] = []

    def get(self, url: str) -> bytes:
        self.requested.append(url)
        if url in self._failing:
            raise FetchError(f"stub: {url} is unreachable")
        if url not in self._pages:
            raise FetchError(f"stub: no page prepared for {url}")
        return self._pages[url]


def make_source(name: str = "Tagesschau", id: str = "ts", lang: str = "de",
                category: tuple[str, ...] = ("politics",),
                link: str = "https://example.invalid/feed.xml") -> FeedSource:
    return FeedSource(name=name, id=id, lang=lang, category=category, link=link)


def make_item(title: str = "Tagesschau", link: str = "https://example.invalid/article",
              published: datetime | None = None,
              source: FeedSource | None = None) -> ArticleRef:
    return ArticleRef(
        title=title,
        link=link,
        published=published if published is not None else datetime(2026, 11, 28, 17, 30, tzinfo=CET),
        source=source if source is not None else make_source(),
    )


def render(scraper_class, link: str, pages: dict[str, bytes],
           title: str = "TITEL AUS DEM RSS-FEED") -> str:
    """Scrape one saved page through a stub transport and return its markdown.

    The title is deliberately unlike anything on the page, so a test can prove
    the heading and the id come from the feed rather than from the document.
    """
    scraper = scraper_class(StubFetcher(pages))
    item = make_item(title=title, link=link, source=make_source(name=scraper_class.__name__))
    return scraper.scrape(item)

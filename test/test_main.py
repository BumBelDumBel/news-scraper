"""End-to-end pipeline through Application.run - offline via StubFetcher."""

import json
from io import StringIO
from pathlib import Path

import pytest

from main import EXIT_OK, EXIT_USAGE_ERROR, Application
from src.logger import Logger
from test.helpers import StubFetcher, fixture_bytes

FEED_URL = "https://example.invalid/feed.xml"
ARTICLE_URL = "https://example.invalid/article-1"
BROKEN_URL = "https://example.invalid/article-broken"

RSS = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test</title>
  <item><title>Erste Meldung</title><link>{ARTICLE_URL}</link>
    <pubDate>Sat, 28 Nov 2026 17:30:00 +0100</pubDate></item>
  <item><title>Zweite ohne Datum</title><link>https://example.invalid/article-2</link>
    </item>
  <item><title>Dritte kaputt</title><link>{BROKEN_URL}</link>
    <pubDate>Sat, 28 Nov 2026 18:00:00 +0100</pubDate></item>
</channel></rss>
""".encode()

CONFIG = [
    {"name": "Tagesschau", "id": "ts", "lang": "de",
     "category": ["politics"], "link": FEED_URL},
    {"name": "Fake Magazine", "id": "fm", "lang": "de",
     "category": ["tech", "gaming"], "link": "https://example.invalid/fm.xml"},
]

PAGES = {FEED_URL: RSS, ARTICLE_URL: fixture_bytes("tagesschau_article_0.html")}


class Harness:
    """One run of the pipeline against a temp export tree and a stub transport."""

    def __init__(self, tmp_path: Path, pages=None, failing=()):
        self.export_dir = tmp_path / "export"
        self.config_path = tmp_path / "config.json"
        self.config_path.write_text(json.dumps(CONFIG), encoding="utf-8")
        self.buffer = StringIO()
        self.logger = Logger(stream=self.buffer, colour=False)
        self.fetcher = StubFetcher(pages if pages is not None else PAGES, failing)

    def run(self, argv: list[str]) -> int:
        app = Application(logger=self.logger, config_path=self.config_path,
                          export_dir=self.export_dir, fetcher=self.fetcher)
        return app.run(argv)

    @property
    def log(self) -> str:
        return self.buffer.getvalue()

    def files(self) -> list[str]:
        return sorted(p.name for p in self.export_dir.rglob("*.md"))


@pytest.fixture
def harness(tmp_path) -> Harness:
    return Harness(tmp_path)


class TestHappyPath:
    def test_a_markdown_file_lands_in_the_feed_folder(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert harness.files() == ["2026-11-28 17-30 RXJzdGUgTWVs.md"]
        path = next(harness.export_dir.rglob("*.md"))
        assert path.read_text(encoding="utf-8").startswith("# Erste Meldung\n")

    def test_undated_and_failing_items_are_logged_and_the_run_still_succeeds(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "no publish date, skipping: 'Zweite ohne Datum'" in harness.log
        assert "could not scrape" in harness.log
        assert "1 saved, 0 already existed, 0 non-article, 1 failed, 1 undated" in harness.log

    def test_the_article_is_not_fetched_again_once_it_is_on_disk(self, harness):
        first = Harness(harness.export_dir.parent)
        assert first.run(["scrape", "-o", "ts"]) == EXIT_OK
        again = Harness(first.export_dir.parent)
        assert again.run(["-d", "scrape", "-o", "ts"]) == EXIT_OK
        assert FEED_URL in again.fetcher.requested
        assert ARTICLE_URL not in again.fetcher.requested
        assert "already on disk, not fetched: 2026-11-28 17-30 RXJzdGUgTWVs.md" in again.log
        assert "1 saved, 0 already existed" in first.log
        assert "0 saved, 1 already existed" in again.log


class TestLogLevels:
    """Per-article chatter is DEBUG and off by default; summaries stay INFO."""

    def test_a_default_run_names_no_individual_article(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "DEBUG" not in harness.log
        assert "saved 2026-11-28 17-30 RXJzdGUgTWVs.md" not in harness.log
        assert "1 saved, 0 already existed, 0 non-article, 1 failed, 1 undated" in harness.log
        assert "[summary] 1 saved" in harness.log

    def test_the_debug_flag_adds_the_per_article_lines(self, harness):
        assert harness.run(["-d", "scrape", "-o", "ts"]) == EXIT_OK
        assert "DEBUG" in harness.log
        assert "saved 2026-11-28 17-30 RXJzdGUgTWVs.md" in harness.log

    def test_anomalies_stay_visible_without_the_flag(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "no publish date, skipping" in harness.log
        assert "could not scrape" in harness.log


class TestMissingScraper:
    def test_a_feed_without_a_scraper_stops_the_run_before_anything_is_fetched(self, harness):
        assert harness.run(["scrape", "-a"]) == EXIT_USAGE_ERROR
        assert "no scraper for feed Fake Magazine (would need src/scrapers/fake_magazine.py)" in harness.log
        assert "implemented feeds: computerbase, ndr, tagesschau" in harness.log
        assert harness.fetcher.requested == []
        assert not harness.export_dir.exists()

    def test_the_error_survives_a_filter_that_only_pulls_in_the_broken_feed(self, harness):
        assert harness.run(["scrape", "-l", "de", "-c", "tech"]) == EXIT_USAGE_ERROR
        assert harness.fetcher.requested == []


class TestSelectorErrors:
    def test_no_arguments_shows_the_help_page(self, harness):
        assert harness.run([]) == EXIT_USAGE_ERROR
        assert "no command given" in harness.log
        assert "usage: python main.py" in harness.log

    def test_an_unknown_id_aborts(self, harness):
        assert harness.run(["scrape", "-o", "es"]) == EXIT_USAGE_ERROR
        assert "'es' is not a valid id" in harness.log

    def test_filters_without_a_match_warn_and_exit_cleanly(self, harness):
        assert harness.run(["scrape", "-c", "finance"]) == EXIT_OK
        assert "no feed matches category=finance - nothing to do" in harness.log
        assert harness.fetcher.requested == []

    def test_a_broken_config_file_is_fatal(self, tmp_path):
        runner = Harness(tmp_path)
        runner.config_path.write_text("{not json", encoding="utf-8")
        assert runner.run(["scrape", "-a"]) == EXIT_USAGE_ERROR
        assert "not valid JSON" in runner.log


class TestFeedFailures:
    def test_an_unreachable_feed_is_logged_and_the_run_continues(self, tmp_path):
        runner = Harness(tmp_path, pages={}, failing=(FEED_URL,))
        assert runner.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "feed not usable:" in runner.log
        assert "0 saved, 0 already existed, 0 non-article pages, 0 article failures" in runner.log

"""End-to-end pipeline through Application.run - offline via StubFetcher."""

import json
import os
import re
import stat
import threading
from datetime import UTC, datetime, timedelta
from io import StringIO
from itertools import count
from pathlib import Path

import pytest

from main import EXIT_FAILURE, EXIT_OK, Application
from src.logger import Logger
from test.helpers import StubFetcher, fixture_bytes

FEED_URL = "https://example.invalid/feed.xml"
ARTICLE_URL = "https://example.invalid/article-1"
ARTICLE2_URL = "https://example.invalid/article-old"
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

FEED2_URL = "https://example.invalid/feed2.xml"

#: Two feeds that both resolve to the tagesschau scraper (same slug, distinct
#: ids), so tests of multi-feed runs have two working feeds to run.
CONFIG_PAIR = [
    {"name": "Tagesschau", "id": "ts", "lang": "de",
     "category": ["politics"], "link": FEED_URL},
    {"name": "tagesschau", "id": "ts2", "lang": "de",
     "category": ["politics"], "link": FEED2_URL},
]


def feed_xml(*items: tuple[str, str]) -> bytes:
    """An RSS feed with one dated item per (title, link) pair."""
    body = "".join(
        f"  <item><title>{title}</title><link>{link}</link>\n"
        f"    <pubDate>Sat, 28 Nov 2026 17:30:00 +0100</pubDate></item>\n"
        for title, link in items)
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<rss version="2.0"><channel><title>Test</title>\n{body}</channel></rss>').encode()

PAGES = {FEED_URL: RSS, ARTICLE_URL: fixture_bytes("tagesschau_article_0.html")}


class Harness:
    """One run of the pipeline against a temp export tree and a stub transport."""

    def __init__(self, tmp_path: Path, pages=None, failing=(), config=None, fetcher=None):
        self.export_dir = tmp_path / "export"
        self.config_path = tmp_path / "config.json"
        self.config_path.write_text(json.dumps(config or CONFIG), encoding="utf-8")
        self.buffer = StringIO()
        self.logger = Logger(stream=self.buffer, colour=False)
        self.fetcher = fetcher if fetcher is not None else StubFetcher(
            pages if pages is not None else PAGES, failing)
        ids = count(1)
        self.id_factory = lambda: f"uuid-{next(ids)}"

    def run(self, argv: list[str]) -> int:
        app = Application(logger=self.logger, config_path=self.config_path,
                          export_dir=self.export_dir, fetcher=self.fetcher,
                          id_factory=self.id_factory)
        return app.run(argv)

    @property
    def log(self) -> str:
        return self.buffer.getvalue()

    def files(self) -> list[str]:
        return sorted(p.name for p in self.export_dir.rglob("*.md"))

    def index(self) -> list[dict]:
        return json.loads((self.export_dir / "index.json").read_text(encoding="utf-8"))


@pytest.fixture
def harness(tmp_path) -> Harness:
    return Harness(tmp_path)


class TestHappyPath:
    def test_a_uuid_markdown_file_lands_in_the_feed_folder(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert harness.files() == ["uuid-1.md"]
        path = next(harness.export_dir.rglob("*.md"))
        assert path.read_text(encoding="utf-8").startswith("# Erste Meldung\n")

    def test_the_manifest_records_the_article_with_utc_date(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert harness.index() == [
            {
                "title": "Erste Meldung",
                "source": "tagesschau",
                "link": ARTICLE_URL,
                "file": "uuid-1",
                "pubDate": "2026-11-28T16:30:00Z",
            }
        ]

    def test_undated_and_failing_items_are_logged_and_the_run_still_succeeds(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "no publish date, skipping: 'Zweite ohne Datum'" in harness.log
        assert "could not scrape" in harness.log
        assert "1 saved, 0 already in index, 0 non-article, 1 failed, 1 undated" in harness.log

    def test_the_article_is_not_fetched_again_once_it_is_in_the_index(self, harness):
        first = Harness(harness.export_dir.parent)
        assert first.run(["scrape", "-o", "ts"]) == EXIT_OK
        again = Harness(first.export_dir.parent)
        assert again.run(["-v", "scrape", "-o", "ts"]) == EXIT_OK
        assert FEED_URL in again.fetcher.requested
        assert ARTICLE_URL not in again.fetcher.requested
        assert f"link already in the index, not fetched: {ARTICLE_URL}" in again.log
        assert "1 saved, 0 already in index" in first.log
        assert "0 saved, 1 already in index" in again.log

    def test_the_manifest_is_only_written_when_the_run_saved_something(self, harness):
        runner = Harness(harness.export_dir.parent, pages={}, failing=(FEED_URL,))
        assert runner.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert not (runner.export_dir / "index.json").exists()


class TestOrphans:
    def test_unindexed_files_are_counted_in_a_closing_warning(self, harness):
        legacy = harness.export_dir / "tagesschau"
        legacy.mkdir(parents=True)
        (legacy / "2026-11-26 09-30 VFNNQy1GYWJy.md").write_text("alt", encoding="utf-8")
        (legacy / "notes.txt").write_text("kein artikel", encoding="utf-8")
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        # the stray .txt counts as an orphan next to the stray .md
        assert "2 orphaned files under export/ - 'list --orphans' shows them" in harness.log

    def test_a_clean_run_says_nothing_about_orphans(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "orphan" not in harness.log

    def test_a_broken_manifest_is_fatal_and_touches_nothing(self, harness):
        harness.export_dir.mkdir(parents=True)
        (harness.export_dir / "index.json").write_text("{not json", encoding="utf-8")
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_FAILURE
        assert "not valid JSON" in harness.log
        assert harness.fetcher.requested == []


class TestManifestWriteFailures:
    """A manifest that cannot be rewritten must never leave phantom entries."""

    def test_scrape_reports_a_blocked_manifest_and_still_closes_cleanly(self, harness):
        harness.export_dir.mkdir(parents=True)
        manifest = harness.export_dir / "index.json"
        manifest.write_text("[]", encoding="utf-8")
        os.chmod(manifest, stat.S_IREAD)
        try:
            assert harness.run(["scrape", "-o", "ts"]) == EXIT_FAILURE
        finally:
            os.chmod(manifest, stat.S_IWRITE | stat.S_IREAD)
        assert "could not write" in harness.log
        assert "[summary] 1 saved" in harness.log
        assert "1 orphaned files" in harness.log
        assert harness.files() == ["uuid-1.md"]

    def test_remove_keeps_every_file_when_the_manifest_rewrite_fails(self, saved):
        manifest = saved.export_dir / "index.json"
        os.chmod(manifest, stat.S_IREAD)
        try:
            assert saved.run(["remove", "--all"]) == EXIT_FAILURE
        finally:
            os.chmod(manifest, stat.S_IWRITE | stat.S_IREAD)
        assert "article files were kept" in saved.log
        assert saved.files() == ["uuid-1.md", "uuid-2.md"]
        assert len(saved.index()) == 2


class TestLogLevels:
    """Per-article chatter is DEBUG and off by default; summaries stay INFO."""

    def test_a_default_run_names_no_individual_article(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "DEBUG" not in harness.log
        assert "saved uuid-1.md" not in harness.log
        assert "1 saved, 0 already in index, 0 non-article, 1 failed, 1 undated" in harness.log
        assert "[summary] 1 saved" in harness.log

    def test_the_verbose_flag_adds_the_per_article_lines(self, harness):
        assert harness.run(["-v", "scrape", "-o", "ts"]) == EXIT_OK
        assert "DEBUG" in harness.log
        assert "saved uuid-1.md" in harness.log

    def test_anomalies_stay_visible_without_the_flag(self, harness):
        assert harness.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "no publish date, skipping" in harness.log
        assert "could not scrape" in harness.log


class TestMissingScraper:
    def test_a_feed_without_a_scraper_stops_the_run_before_anything_is_fetched(self, harness):
        assert harness.run(["scrape", "-a"]) == EXIT_FAILURE
        assert "no scraper for feed Fake Magazine (would need src/scrapers/fake_magazine.py)" in harness.log
        assert "implemented feeds: computerbase, ndr, tagesschau" in harness.log
        assert harness.fetcher.requested == []
        assert not harness.export_dir.exists()

    def test_the_error_survives_a_filter_that_only_pulls_in_the_broken_feed(self, harness):
        assert harness.run(["scrape", "-l", "de", "-c", "tech"]) == EXIT_FAILURE
        assert harness.fetcher.requested == []


class TestSelectorErrors:
    def test_a_call_without_a_command_stops_through_argparse(self, harness):
        with pytest.raises(SystemExit) as caught:
            harness.run([])
        assert caught.value.code != 0

    def test_an_unknown_id_aborts(self, harness):
        assert harness.run(["scrape", "-o", "es"]) == EXIT_FAILURE
        assert "'es' is not a valid id" in harness.log

    def test_filters_without_a_match_warn_and_exit_cleanly(self, harness):
        assert harness.run(["scrape", "-c", "finance"]) == EXIT_OK
        assert "no feed matches category=finance - nothing to do" in harness.log
        assert harness.fetcher.requested == []

    def test_a_broken_config_file_is_fatal(self, tmp_path):
        runner = Harness(tmp_path)
        runner.config_path.write_text("{not json", encoding="utf-8")
        assert runner.run(["scrape", "-a"]) == EXIT_FAILURE
        assert "not valid JSON" in runner.log


class TestFeedFailures:
    def test_an_unreachable_feed_is_logged_and_the_run_continues(self, tmp_path):
        runner = Harness(tmp_path, pages={}, failing=(FEED_URL,))
        assert runner.run(["scrape", "-o", "ts"]) == EXIT_OK
        assert "feed not usable:" in runner.log
        assert "0 saved, 0 already in index, 0 non-article pages, 0 article failures" in runner.log


# ------------------------------------------------------------- concurrent feeds

CRASH_URL = "https://example.invalid/article-crash"


class OverlapFetcher(StubFetcher):
    """Holds every URL in ``gated`` on a two-party barrier.

    A sequential run blocks in the first feed and times out into a crash; a
    parallel one releases both - the offline proof that feeds overlap.
    """

    def __init__(self, pages: dict[str, bytes], gated: tuple[str, ...]):
        super().__init__(pages)
        self._gated = set(gated)
        self._barrier = threading.Barrier(2)

    def get(self, url: str) -> bytes:
        if url in self._gated:
            self._barrier.wait(timeout=5)
        return super().get(url)


class CrashFetcher(StubFetcher):
    """Answers one URL with a plain RuntimeError: the kind of bug no feed loop
    catches, which the feed thread must report instead of dying silently."""

    def __init__(self, pages: dict[str, bytes], crashing: tuple[str, ...]):
        super().__init__(pages)
        self._crashing = set(crashing)

    def get(self, url: str) -> bytes:
        if url in self._crashing:
            raise RuntimeError("boom")
        return super().get(url)


class TestConcurrentFeeds:
    def test_the_feeds_are_scraped_at_the_same_time(self, tmp_path):
        pages = {FEED_URL: feed_xml(("Erste Meldung", ARTICLE_URL)),
                 FEED2_URL: feed_xml(("Zweite Meldung", ARTICLE2_URL)),
                 ARTICLE_URL: fixture_bytes("tagesschau_article_0.html"),
                 ARTICLE2_URL: fixture_bytes("tagesschau_article_2.html")}
        runner = Harness(tmp_path, config=CONFIG_PAIR,
                         fetcher=OverlapFetcher(pages, (FEED_URL, FEED2_URL)))
        assert runner.run(["scrape", "-a"]) == EXIT_OK
        assert "crashed while scraping" not in runner.log
        assert {FEED_URL, FEED2_URL} <= set(runner.fetcher.requested)
        # The merge folds the outcomes in config order no matter which thread
        # finished first, so the manifest matches a sequential run.
        assert [entry["title"] for entry in runner.index()] == ["Erste Meldung", "Zweite Meldung"]

    def test_a_link_two_feeds_carry_is_saved_once(self, tmp_path):
        pages = {FEED_URL: feed_xml(("Erste Meldung", ARTICLE_URL)),
                 FEED2_URL: feed_xml(("Erste Meldung copy", ARTICLE_URL)),
                 ARTICLE_URL: fixture_bytes("tagesschau_article_0.html")}
        runner = Harness(tmp_path, config=CONFIG_PAIR, pages=pages)
        assert runner.run(["scrape", "-a"]) == EXIT_OK
        assert runner.files() == ["uuid-1.md"]
        assert [entry["title"] for entry in runner.index()] == ["Erste Meldung"]
        assert "1 saved, 1 already in index" in runner.log
        assert "orphan" not in runner.log
        # Both feeds fetched the page - the cost accepted in the task.
        assert runner.fetcher.requested.count(ARTICLE_URL) == 2

    def test_a_crashing_feed_is_reported_and_its_work_is_salvaged(self, tmp_path):
        pages = {FEED_URL: feed_xml(("Erste Meldung", ARTICLE_URL), ("Kaputt", CRASH_URL)),
                 FEED2_URL: feed_xml(("Zweite Meldung", ARTICLE2_URL)),
                 ARTICLE_URL: fixture_bytes("tagesschau_article_0.html"),
                 ARTICLE2_URL: fixture_bytes("tagesschau_article_2.html")}
        runner = Harness(tmp_path, config=CONFIG_PAIR,
                         fetcher=CrashFetcher(pages, crashing=(CRASH_URL,)))
        assert runner.run(["scrape", "-a"]) == EXIT_OK
        assert "[Tagesschau] crashed while scraping: RuntimeError: boom" in runner.log
        assert "[Tagesschau] 1 of 2 articles were salvaged from the crash" in runner.log
        assert "2 items:" not in runner.log
        assert "2 saved, 0 already in index" in runner.log
        assert "1 feed failures" in runner.log
        # The articles scraped before the crash are kept, in config feed order.
        assert runner.files() == ["uuid-1.md", "uuid-2.md"]
        assert [entry["title"] for entry in runner.index()] == ["Erste Meldung", "Zweite Meldung"]


# ---------------------------------------------------------- storage commands

def stamp(hours_ago: float) -> str:
    """An RFC-822 pubDate the given number of hours in the past."""
    return (datetime.now(UTC) - timedelta(hours=hours_ago)).strftime("%a, %d %b %Y %H:%M:%S +0000")


RSS_BOTH = f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Test</title>
  <item><title>Frische Meldung</title><link>{ARTICLE_URL}</link>
    <pubDate>{stamp(2)}</pubDate></item>
  <item><title>Alte Meldung</title><link>{ARTICLE2_URL}</link>
    <pubDate>{stamp(30)}</pubDate></item>
</channel></rss>
""".encode()

PAGES_BOTH = {
    FEED_URL: RSS_BOTH,
    ARTICLE_URL: fixture_bytes("tagesschau_article_0.html"),
    ARTICLE2_URL: fixture_bytes("tagesschau_article_2.html"),
}


def table_rows(log: str) -> list[str]:
    """The plain output lines - table rows - without any log prefix."""
    return [line for line in log.splitlines() if re.match(r"\s*\d+ \d{4}-", line)]


class StorageHarness(Harness):
    """A harness whose feed carries one fresh and one old article."""

    def __init__(self, tmp_path: Path, **kwargs):
        super().__init__(tmp_path, pages=PAGES_BOTH, **kwargs)


@pytest.fixture
def saved(tmp_path) -> StorageHarness:
    runner = StorageHarness(tmp_path)
    assert runner.run(["scrape", "-o", "ts"]) == EXIT_OK
    return runner


class TestList:
    def test_the_table_shows_index_time_feed_and_title(self, saved):
        assert saved.run(["list"]) == EXIT_OK
        rows = table_rows(saved.log)
        assert len(rows) == 2
        assert rows[0].split()[0] == "0" and "Frische Meldung" in rows[0]
        assert rows[1].split()[0] == "1" and "Alte Meldung" in rows[1]
        assert "tagesschau" in rows[0]

    def test_the_time_filter_keeps_only_young_articles(self, saved):
        assert saved.run(["list", "-t", "4"]) == EXIT_OK
        rows = table_rows(saved.log)
        assert len(rows) == 1 and "Frische Meldung" in rows[0]

    def test_the_feed_filter_takes_config_ids(self, saved):
        assert saved.run(["list", "-o", "ts"]) == EXIT_OK
        assert len(table_rows(saved.log)) == 2
        assert saved.run(["list", "-o", "fm"]) == EXIT_OK
        assert "no articles to list" in saved.log

    def test_an_unknown_feed_id_fails_the_list(self, saved):
        assert saved.run(["list", "-o", "es"]) == EXIT_FAILURE
        assert "'es' is not a valid id" in saved.log

    def test_filters_combine(self, saved):
        assert saved.run(["list", "-t", "4", "-o", "ts"]) == EXIT_OK
        rows = table_rows(saved.log)
        assert len(rows) == 1 and "Frische Meldung" in rows[0]

    def test_list_on_an_untouched_export_finds_nothing(self, tmp_path):
        runner = StorageHarness(tmp_path)
        assert runner.run(["list"]) == EXIT_OK
        assert "no articles to list" in runner.log

    def test_orphans_are_listed_by_their_path(self, saved):
        stray = saved.export_dir / "tagesschau" / "alt.md"
        stray.write_text("ohne index", encoding="utf-8")
        assert saved.run(["list", "--orphans"]) == EXIT_OK
        # Paths are printed relative to export/, with the OS separator.
        assert Path("tagesschau", "alt.md") in [
            Path(line) for line in saved.log.splitlines() if "alt.md" in line]
        assert "uuid-1" not in saved.log

    def test_no_orphans_says_so(self, saved):
        assert saved.run(["list", "--orphans"]) == EXIT_OK
        assert "no orphaned files under export/" in saved.log

    def test_short_lists_index_and_title_only(self, saved):
        assert saved.run(["list", "-s"]) == EXIT_OK
        # Plain output lines carry no log prefix.
        rows = [line for line in saved.log.splitlines() if not re.match(r"\d\d:\d\d:\d\d ", line)]
        assert rows == ["0 Frische Meldung", "1 Alte Meldung"]


class TestRemove:
    def test_the_time_filter_removes_only_old_articles_with_their_entries(self, saved):
        assert saved.run(["remove", "-t", "4"]) == EXIT_OK
        assert saved.files() == ["uuid-1.md"]
        assert [entry["title"] for entry in saved.index()] == ["Frische Meldung"]
        assert "removed 1 of 2 articles" in saved.log

    def test_all_takes_everything_and_leaves_an_empty_index(self, saved):
        assert saved.run(["remove", "--all"]) == EXIT_OK
        assert saved.files() == []
        assert saved.index() == []

    def test_removing_nothing_says_so_and_touches_nothing(self, saved):
        assert saved.run(["remove", "-t", "1000"]) == EXIT_OK
        assert "nothing to remove" in saved.log
        assert len(saved.files()) == 2
        assert len(saved.index()) == 2

    def test_orphan_files_are_deleted_and_the_index_stays(self, saved):
        stray = saved.export_dir / "tagesschau" / "alt.md"
        stray.write_text("ohne index", encoding="utf-8")
        assert saved.run(["remove", "--orphans"]) == EXIT_OK
        assert not stray.exists()
        assert saved.files() == ["uuid-1.md", "uuid-2.md"]
        assert len(saved.index()) == 2

    def test_an_aged_article_whose_file_is_gone_still_loses_its_entry(self, saved):
        (saved.export_dir / "tagesschau" / "uuid-2.md").unlink()
        assert saved.run(["remove", "-t", "4"]) == EXIT_OK
        assert [entry["title"] for entry in saved.index()] == ["Frische Meldung"]


class TestGet:
    def test_one_index_prints_the_markdown(self, saved):
        assert saved.run(["get", "0"]) == EXIT_OK
        assert "# Frische Meldung" in saved.log

    def test_several_indexes_are_split_by_a_dashed_line(self, saved):
        assert saved.run(["get", "0", "1"]) == EXIT_OK
        assert "\n" + "-" * 60 + "\n" in saved.log
        assert "# Frische Meldung" in saved.log and "# Alte Meldung" in saved.log

    def test_an_index_outside_the_list_is_an_error(self, saved):
        assert saved.run(["get", "5"]) == EXIT_FAILURE
        assert "no article at index 5 - the index holds 2 articles" in saved.log

    def test_an_entry_whose_file_is_missing_is_an_error(self, saved):
        (saved.export_dir / "tagesschau" / "uuid-1.md").unlink()
        assert saved.run(["get", "0"]) == EXIT_FAILURE
        assert "article file not on disk" in saved.log

    def test_an_unreadable_article_file_is_logged_not_a_traceback(self, saved):
        (saved.export_dir / "tagesschau" / "uuid-1.md").write_bytes(b"\xffnot utf-8\xfe")
        assert saved.run(["get", "0"]) == EXIT_FAILURE
        assert "could not read" in saved.log

    def test_get_without_an_index_stops_through_argparse(self, saved):
        with pytest.raises(SystemExit) as caught:
            saved.run(["get"])
        assert caught.value.code != 0

    def test_a_negative_index_stops_through_argparse(self, saved, capsys):
        # The parser rejects it: '-1' would wrap a Python list, not name a position.
        with pytest.raises(SystemExit) as caught:
            saved.run(["get", "-1"])
        assert caught.value.code != 0
        assert "negative" in capsys.readouterr().err


class TestMcpCommand:
    """The mcp command only starts the server; the tools have their own tests."""

    @staticmethod
    def served(monkeypatch) -> list:
        import mcp_server

        calls: list = []
        monkeypatch.setattr(mcp_server, "serve", lambda *, host, port: calls.append((host, port)))
        return calls

    def test_stdio_and_http_reach_the_server_as_asked(self, monkeypatch):
        calls = self.served(monkeypatch)
        application = Application(logger=Logger(stream=StringIO()))
        assert application.run(["mcp"]) == EXIT_OK
        assert application.run(["mcp", "--host", "0.0.0.0", "--port", "8000"]) == EXIT_OK
        assert calls == [(None, None), ("0.0.0.0", 8000)]

    def test_the_mcp_run_logs_nothing(self, monkeypatch):
        # Under stdio the logger's stream would be the protocol wire.
        self.served(monkeypatch)
        log = StringIO()
        assert Application(logger=Logger(stream=log)).run(["mcp"]) == EXIT_OK
        assert log.getvalue() == ""

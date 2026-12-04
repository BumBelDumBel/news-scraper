"""Entry point of the news scraper.

main.py holds no scraping logic of its own: it wires the components into the
project's pipeline - arguments, config, feed selection, pre-flight scraper
check, per item skip/fetch, save - and chooses the log level for each failure.
Each selected feed is scraped in its own thread; the items of one feed stay
sequential. The threads only download and convert: the index, the run stats
and the export files belong to the main thread, which merges every feed's
local outcome once all threads have finished.

export/index.json is the record: an article whose link is in the manifest is
never fetched again, and the manifest is rewritten once per run, after every
feed has been processed. Any file under export/ that the manifest does not
list - the manifest itself apart - is an orphan and gets counted in a closing
warning.

Usage:  python main.py [-v] scrape -a | scrape -o "ts ndr" | scrape -l de -c politics
        python main.py list [-t 8] [-o "ts"] | list --orphans
        python main.py remove -t 24 | remove --all | remove --orphans
        python main.py get 0 3
        python main.py mcp [--host HOST --port PORT]
        python main.py -h  lists the commands; <command> -h explains the options
        -v switches on the per-article DEBUG lines, off by default
"""

from __future__ import annotations

import sys
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

from src.cli import (
    Cli,
    GetArgs,
    ListArgs,
    McpArgs,
    RemoveArgs,
    Selection,
)
from src.fetcher import Fetcher
from src.index import ArticleIndex, IndexFormatError
from src.logger import Logger
from src.rss_reader import (
    ArticleRef,
    ConfigError,
    FeedLoadError,
    FeedSource,
    RssReader,
    UnknownIdError,
)
from src.saver import ArticleSaver
from src.scraper import ArticleScraper, ScrapeError, SkipItem
from src.scrapers import known_slugs, scraper_class

REPO_ROOT = Path(__file__).resolve().parent
CONFIG_PATH = REPO_ROOT / "config.json"
EXPORT_DIR = REPO_ROOT / "export"

EXIT_OK = 0
EXIT_FAILURE = 1


@dataclass
class RunStats:
    """Counters for the closing summary line."""

    saved: int = 0
    already_known: int = 0
    undated: int = 0
    non_articles: int = 0
    article_failures: int = 0
    feed_failures: int = 0

    def summary(self) -> str:
        return (f"{self.saved} saved, {self.already_known} already in index, "
                f"{self.non_articles} non-article pages, {self.article_failures} article "
                f"failures, {self.undated} undated items, {self.feed_failures} feed failures")


@dataclass
class FeedOutcome:
    """What one feed thread produced; nothing in it is shared.

    ``articles`` pairs every scraped item with its markdown, waiting for the
    main thread to save and index it. A feed whose load failed or whose thread
    crashed sets ``failed``: it stays counted as a feed failure, but the
    articles already scraped are still salvaged at merge.
    """

    source: FeedSource
    item_count: int = 0
    articles: list[tuple[ArticleRef, str]] = field(default_factory=list)
    already_known: int = 0
    non_articles: int = 0
    article_failures: int = 0
    undated: int = 0
    failed: bool = False


class Application:
    """The pipeline; every collaborator is injectable so tests run offline."""

    def __init__(self, logger: Logger | None = None, config_path: Path = CONFIG_PATH,
                 export_dir: Path = EXPORT_DIR, fetcher: Fetcher | None = None,
                 id_factory: Callable[[], str] | None = None) -> None:
        self._logger = logger if logger is not None else Logger()
        self._config_path = Path(config_path)
        self._cli = Cli()
        self._fetcher = fetcher if fetcher is not None else Fetcher(logger=self._logger)
        self._reader = RssReader(self._fetcher, self._logger)
        saver_args = {} if id_factory is None else {"id_factory": id_factory}
        self._saver = ArticleSaver(Path(export_dir), self._logger, **saver_args)
        self._index = ArticleIndex(Path(export_dir), self._logger)

    # ------------------------------------------------------------------ public

    def run(self, argv: list[str]) -> int:
        invocation = self._cli.parse(argv)
        if invocation.verbose:
            self._logger.enable_debug()
        # The cli maps every command to its own argument type, so the type is
        # the dispatch: scrape carries a Selection, storage a ListArgs,
        # RemoveArgs or GetArgs.
        args = invocation.args
        if isinstance(args, Selection):
            return self._run_scrape(args)
        if isinstance(args, ListArgs):
            return self._run_list(args)
        if isinstance(args, RemoveArgs):
            return self._run_remove(args)
        if isinstance(args, McpArgs):
            return self._run_mcp(args)
        return self._run_get(args)

    # --------------------------------------------------------------- internals

    def _load_index(self) -> bool:
        """Read the manifest; False means the command must abort."""
        try:
            self._index.load()
        except IndexFormatError as error:
            self._logger.fatal(str(error))
            return False
        return True

    def _run_scrape(self, selection: Selection) -> int:
        try:
            sources = self._reader.select(self._reader.read_config(self._config_path), selection)
        except ConfigError as error:
            self._logger.fatal(str(error))
            return EXIT_FAILURE
        except UnknownIdError as error:
            self._logger.warning(str(error))
            return EXIT_FAILURE

        if not sources:
            self._logger.warning(f"no feed matches {selection.describe()} - nothing to do")
            return EXIT_OK

        if not self._load_index():
            return EXIT_FAILURE

        scrapers = self._resolve_scrapers(sources)
        if scrapers is None:
            return EXIT_FAILURE

        self._logger.info(
            f"running {selection.describe()} -> "
            + ", ".join(f"{source.name} ({source.id})" for source in sources))

        stats = RunStats()
        known_links = self._index.links
        self._merge_feeds(self._scrape_feeds(sources, scrapers, known_links), stats, known_links)
        manifest_written = True
        if stats.saved:
            manifest_written = self._index.save()
        self._logger.info(stats.summary(), component="summary")
        self._warn_orphans()
        return EXIT_OK if manifest_written else EXIT_FAILURE

    def _warn_orphans(self) -> None:
        """The manifest is the record: unlisted files under export/ are
        leftovers of an interrupted run (or of hand-keeping), and the user has
        to see that.
        The count comes from disk, not from memory - if the manifest rewrite
        failed, the in-memory list knows articles the record does not."""
        try:
            self._index.load()
        except IndexFormatError:
            self._logger.warning("export/index.json is not readable - every article "
                                 "file under export/ counts as an orphan")
        orphans = self._index.unindexed_markdown()
        if orphans:
            self._logger.warning(
                f"{len(orphans)} orphaned files under export/ - "
                f"'list --orphans' shows them")

    # ------------------------------------------------------ storage: list/remove/get

    GET_SEPARATOR = "-" * 60

    def _run_list(self, args: ListArgs) -> int:
        if not self._load_index():
            return EXIT_FAILURE
        if args.orphans:
            orphans = self._index.unindexed_markdown()
            if not orphans:
                self._logger.info("no orphaned files under export/")
            for path in orphans:
                self._logger.plain(str(path.relative_to(self._index.root)))
            return EXIT_OK

        rows = list(enumerate(self._index.entries))
        if args.ids:
            slugs = self._slugs_for_ids(args.ids)
            if slugs is None:
                return EXIT_FAILURE
            rows = [(index, entry) for index, entry in rows if entry.source in slugs]
        if args.hours is not None:
            cutoff = datetime.now(UTC) - timedelta(hours=args.hours)
            rows = [(index, entry) for index, entry in rows if entry.published >= cutoff]
        if not rows:
            self._logger.info("no articles to list")
            return EXIT_OK

        index_width = max(len(str(index)) for index, _ in rows)
        source_width = max(len(entry.source) for _, entry in rows)
        for index, entry in rows:
            if args.short:
                self._logger.plain(f"{index:>{index_width}} {entry.title}")
            else:
                self._logger.plain(f"{index:>{index_width}} {entry.published_utc_iso} "
                                   f"{entry.source:<{source_width}} {entry.title}")
        return EXIT_OK

    def _run_remove(self, args: RemoveArgs) -> int:
        if not self._load_index():
            return EXIT_FAILURE
        if args.orphans:
            orphans = self._index.unindexed_markdown()
            failures = self._delete_files(orphans)
            self._logger.info(f"removed {len(orphans) - failures} of "
                              f"{len(orphans)} orphan files")
            return EXIT_FAILURE if failures else EXIT_OK

        entries = self._index.entries
        if args.everything:
            doomed = list(enumerate(entries))
        elif args.hours is not None:
            cutoff = datetime.now(UTC) - timedelta(hours=args.hours)
            doomed = [(index, entry) for index, entry in enumerate(entries)
                      if entry.published < cutoff]
        else:  # unreachable: the parser requires exactly one of the three
            doomed = []
        if not doomed:
            self._logger.info("nothing to remove")
            return EXIT_OK

        doomed_indices = {index for index, _ in doomed}
        self._index.set_entries([entry for index, entry in enumerate(entries)
                                 if index not in doomed_indices])
        # Manifest first, files second: if the rewrite fails nothing is deleted
        # and the next run sees exactly the old state. If a deletion fails, the
        # leftover file becomes an orphan - visible and removable, never a
        # phantom entry that suppresses re-scraping forever.
        if not self._index.save():
            self._logger.error("article files were kept - the index was not rewritten")
            return EXIT_FAILURE
        failures = self._delete_files([self._index.path_for(entry) for _, entry in doomed])
        self._logger.info(f"removed {len(doomed)} of {len(entries)} articles")
        return EXIT_FAILURE if failures else EXIT_OK

    def _run_get(self, args: GetArgs) -> int:
        if not self._load_index():
            return EXIT_FAILURE
        entries = self._index.entries
        invalid = [index for index in args.indexes if not 0 <= index < len(entries)]
        if invalid:
            self._logger.error(
                "no article at index " + ", ".join(str(index) for index in invalid)
                + f" - the index holds {len(entries)} articles")
            return EXIT_FAILURE
        paths = [self._index.path_for(entries[index]) for index in args.indexes]
        missing = [path for path in paths if not path.is_file()]
        if missing:
            self._logger.error("article file not on disk: "
                               + ", ".join(str(path) for path in missing))
            return EXIT_FAILURE
        for number, path in enumerate(paths):
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as error:
                self._logger.error(f"could not read {path}: {error}")
                return EXIT_FAILURE
            if number:
                self._logger.plain(self.GET_SEPARATOR)
            self._logger.plain(text.rstrip("\n"))
        return EXIT_OK

    def _run_mcp(self, args: McpArgs) -> int:
        """Serve the MCP tools until the process is stopped.

        The import is late: ``mcp_server.py`` imports from this module, so the
        cycle only resolves while ``main`` is already running. Nothing is
        logged on this path - under stdio the logger's stream is the protocol
        wire, and a stray log line there corrupts it.
        """
        import mcp_server

        mcp_server.serve(host=args.host, port=args.port)
        return EXIT_OK

    def _slugs_for_ids(self, ids: tuple[str, ...]) -> set[str] | None:
        """Feed ids are config's closed vocabulary: unknown ids abort, as in scrape."""
        try:
            sources = self._reader.select(self._reader.read_config(self._config_path),
                                          Selection(ids=ids))
        except ConfigError as error:
            self._logger.fatal(str(error))
            return None
        except UnknownIdError as error:
            self._logger.warning(str(error))
            return None
        return {source.slug for source in sources}

    def _delete_files(self, paths: list[Path]) -> int:
        """Delete every path; missing files are fine, errors are logged. Returns failures."""
        failures = 0
        for path in paths:
            try:
                path.unlink(missing_ok=True)
            except OSError as error:
                self._logger.error(f"could not delete {path}: {error}")
                failures += 1
        return failures

    def _resolve_scrapers(
            self, sources: list[FeedSource]) -> dict[str, type[ArticleScraper]] | None:
        """Pre-flight check: a feed without an implementation stops the run."""
        resolved: dict[str, type[ArticleScraper]] = {}
        missing: list[str] = []
        for source in sources:
            found = scraper_class(source.slug)
            if found is None:
                missing.append(f"{source.name} (would need src/scrapers/{source.slug}.py)")
            else:
                resolved[source.slug] = found
        if missing:
            self._logger.error(
                "no scraper for feed " + ", ".join(missing)
                + f" - implemented feeds: {', '.join(known_slugs())}")
            return None
        return resolved

    # ------------------------------------------------------ feed threads and merge

    def _scrape_feeds(self, sources: list[FeedSource],
                      scrapers: dict[str, type[ArticleScraper]],
                      known_links: set[str]) -> list[FeedOutcome]:
        """One thread per feed, uncapped - config holds a handful of feeds.

        The run waits for every thread. ``known_links`` is shared read-only:
        it is the manifest loaded before the threads start, and only the
        merge below ever writes index, stats or files.
        """
        with ThreadPoolExecutor(max_workers=len(sources)) as pool:
            futures = [pool.submit(self._scrape_feed, source, scrapers[source.slug], known_links)
                       for source in sources]
            return [future.result() for future in futures]

    def _scrape_feed(self, source: FeedSource,
                     implementation: type[ArticleScraper],
                     known_links: set[str]) -> FeedOutcome:
        """Download one feed and scrape its items, in its own thread.

        Everything stays in the returned outcome. An unexpected exception
        must not end the run silently: it is logged as that feed failing,
        while whatever the feed had scraped up to the crash is kept for the
        merge to salvage.
        """
        outcome = FeedOutcome(source=source)
        try:
            self._scrape_items(source, implementation, known_links, outcome)
        except FeedLoadError as error:
            self._logger.error(f"feed not usable: {error}", source.name)
            outcome.failed = True
        except Exception as error:
            self._logger.error(
                f"crashed while scraping: {type(error).__name__}: {error}", source.name)
            outcome.failed = True
        return outcome

    def _scrape_items(self, source: FeedSource, implementation: type[ArticleScraper],
                      known_links: set[str], outcome: FeedOutcome) -> None:
        feed = self._reader.load_feed(source)
        outcome.item_count = len(feed.items)
        scraper = implementation(self._fetcher)
        for item in feed.items:
            if item.published is None:
                self._logger.warning(f"no publish date, skipping: {item.title!r}", source.name)
                outcome.undated += 1
                continue
            if item.link in known_links:
                # Known before fetching: saves the HTTP request, not just the write.
                self._logger.debug(f"link already in the index, not fetched: {item.link}",
                                   source.name)
                outcome.already_known += 1
                continue
            try:
                markdown = scraper.scrape(item)
            except SkipItem as error:
                self._logger.debug(f"skipping: {error}", source.name)
                outcome.non_articles += 1
                continue
            except ScrapeError as error:
                self._logger.warning(f"could not scrape: {error}", source.name)
                outcome.article_failures += 1
                continue
            outcome.articles.append((item, markdown))

    def _merge_feeds(self, outcomes: list[FeedOutcome], stats: RunStats,
                     known_links: set[str]) -> None:
        """Fold each feed's outcome into the run, in config feed order.

        Only here do the index, the stats and the export files move, so the
        manifest ends up exactly as a sequential run would have written it.
        A link two feeds carried in one run is kept for the first (it was
        fetched twice, the accepted cost) and counted as known for the other.
        A crashed feed still counts as one feed failure, but its scraped
        articles are salvaged - the fetches already paid for are not thrown
        away - and its salvage line stands in for that feed's per-feed
        summary.
        """
        for outcome in outcomes:
            if outcome.failed and outcome.articles:
                self._logger.info(
                    f"{len(outcome.articles)} of {outcome.item_count} articles "
                    "were salvaged from the crash", outcome.source.name)
            saved = failed = 0
            for item, markdown in outcome.articles:
                if item.link in known_links:
                    outcome.already_known += 1
                    continue
                path = self._saver.path_for(item)
                if self._saver.save(path, markdown):
                    self._index.add(item, path.stem)
                    known_links.add(item.link)
                    self._logger.debug(f"saved {path.name} <- {item.link}", outcome.source.name)
                    saved += 1
                else:
                    failed += 1
            stats.saved += saved
            stats.already_known += outcome.already_known
            stats.non_articles += outcome.non_articles
            stats.article_failures += outcome.article_failures + failed
            stats.undated += outcome.undated
            if outcome.failed:
                stats.feed_failures += 1
                continue
            self._logger.info(
                f"{outcome.item_count} items: {saved} saved, "
                f"{outcome.already_known} already in index, {outcome.non_articles} "
                f"non-article, {outcome.article_failures + failed} failed, "
                f"{outcome.undated} undated", outcome.source.name)


def main(argv: list[str] | None = None) -> int:
    return Application().run(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    sys.exit(main())

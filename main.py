"""Entry point of the news scraper.

main.py holds no scraping logic of its own: it wires the components into the
project's pipeline - arguments, config, feed selection, pre-flight scraper
check, per item skip/fetch, save - and maps each failure to the exit code and
log level the pipeline prescribes.

Usage:  python main.py [-d] scrape -a | scrape -o "ts ndr" | scrape -l de -c politics
        python main.py -h  lists the commands; scrape -h explains the selectors
        -d switches on the per-article DEBUG lines, off by default
"""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from src.cli import Cli, UsageError
from src.fetcher import Fetcher
from src.logger import Logger
from src.rss_reader import (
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
EXIT_USAGE_ERROR = 1


@dataclass
class RunStats:
    """Counters for the closing summary line."""

    saved: int = 0
    already_there: int = 0
    undated: int = 0
    non_articles: int = 0
    article_failures: int = 0
    feed_failures: int = 0

    def summary(self) -> str:
        return (f"{self.saved} saved, {self.already_there} already existed, "
                f"{self.non_articles} non-article pages, {self.article_failures} article "
                f"failures, {self.undated} undated items, {self.feed_failures} feed failures")


class Application:
    """The pipeline; every collaborator is injectable so tests run offline."""

    def __init__(self, logger: Logger | None = None, config_path: Path = CONFIG_PATH,
                 export_dir: Path = EXPORT_DIR, fetcher: Fetcher | None = None) -> None:
        self._logger = logger if logger is not None else Logger()
        self._config_path = Path(config_path)
        self._cli = Cli()
        self._fetcher = fetcher if fetcher is not None else Fetcher(logger=self._logger)
        self._reader = RssReader(self._fetcher, self._logger)
        self._saver = ArticleSaver(Path(export_dir), self._logger)

    # ------------------------------------------------------------------ public

    def run(self, argv: list[str]) -> int:
        try:
            invocation = self._cli.parse(argv)
        except UsageError as error:
            self._logger.warning(str(error))
            if error.help_text:
                self._logger.plain(error.help_text)
            return EXIT_USAGE_ERROR
        if invocation.debug:
            self._logger.enable_debug()
        selection = invocation.selection

        try:
            sources = self._reader.select(self._reader.read_config(self._config_path), selection)
        except ConfigError as error:
            self._logger.fatal(str(error))
            return EXIT_USAGE_ERROR
        except UnknownIdError as error:
            self._logger.warning(str(error))
            return EXIT_USAGE_ERROR

        if not sources:
            self._logger.warning(f"no feed matches {selection.describe()} - nothing to do")
            return EXIT_OK

        scrapers = self._resolve_scrapers(sources)
        if scrapers is None:
            return EXIT_USAGE_ERROR

        self._logger.info(
            f"running {selection.describe()} -> "
            + ", ".join(f"{source.name} ({source.id})" for source in sources))

        stats = RunStats()
        for source in sources:
            self._run_feed(source, scrapers[source.slug], stats)
        self._logger.info(stats.summary(), component="summary")
        return EXIT_OK

    # --------------------------------------------------------------- internals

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

    def _run_feed(self, source: FeedSource, implementation: type[ArticleScraper],
                  stats: RunStats) -> None:
        component = source.name
        try:
            feed = self._reader.load_feed(source)
        except FeedLoadError as error:
            self._logger.error(f"feed not usable: {error}", component)
            stats.feed_failures += 1
            return

        scraper = implementation(self._fetcher)
        saved = skipped = failed = undated = non_article = 0
        for item in feed.items:
            if item.published is None:
                self._logger.warning(f"no publish date, skipping: {item.title!r}", component)
                undated += 1
                continue
            path = self._saver.path_for(item)
            if self._saver.exists(path):
                # Known before fetching: saves the HTTP request, not just the write.
                self._logger.debug(f"already on disk, not fetched: {path.name}", component)
                skipped += 1
                continue
            try:
                markdown = scraper.scrape(item)
            except SkipItem as error:
                self._logger.debug(f"skipping: {error}", component)
                non_article += 1
                continue
            except ScrapeError as error:
                self._logger.warning(f"could not scrape: {error}", component)
                failed += 1
                continue
            if self._saver.save(path, markdown):
                self._logger.debug(f"saved {path.name} <- {item.link}", component)
                saved += 1
            else:
                failed += 1

        stats.saved += saved
        stats.already_there += skipped
        stats.article_failures += failed
        stats.undated += undated
        stats.non_articles += non_article
        self._logger.info(
            f"{len(feed.items)} items: {saved} saved, {skipped} already existed, "
            f"{non_article} non-article, {failed} failed, {undated} undated", component)


def main(argv: list[str] | None = None) -> int:
    return Application().run(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":
    sys.exit(main())

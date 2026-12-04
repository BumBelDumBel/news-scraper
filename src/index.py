"""export/index.json: the record of every saved article.

The index is the record of the export tree. It holds each article's title, the feed
slug it came from, the link it was scraped from, the uuid-named file and the publish
time as UTC. A file under export/ that is not listed here is an orphan, and an
article's identity is its position in the list (first entry = index 0).

Dates are stored as ISO-8601 UTC ('Z'). Feed parsing keeps the offset the feed
states; this module is the only place that converts.

``source`` and ``file`` are joined into filesystem paths, so the load step
validates them: ``source`` must be what naming.slug can produce, ``file`` a
plain name without dots or separators. A manifest that steers paths outside
export/ is rejected as malformed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from src.rss_reader import ArticleRef

if TYPE_CHECKING:
    from src.logger import Logger

INDEX_FILE_NAME = "index.json"
_ENTRY_KEYS = ("title", "source", "link", "file", "pubDate")

#: What naming.slug can produce - anything else could steer the path elsewhere.
_SLUG_PATTERN = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)*\Z")
#: A plain file name: uuid characters only, so no dots, no separators, no '..'.
_FILE_PATTERN = re.compile(r"[A-Za-z0-9_-]+\Z")


class IndexFormatError(Exception):
    """index.json exists but is not a readable manifest - fatal for every command."""


@dataclass(frozen=True)
class IndexEntry:
    """One article as the manifest records it."""

    title: str
    source: str
    link: str
    file: str
    published: datetime  # always UTC

    @property
    def published_utc_iso(self) -> str:
        return self.published.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


class ArticleIndex:
    """The manifest list in memory, backed by export/index.json."""

    def __init__(self, export_dir: Path, logger: Logger | None = None) -> None:
        self._dir = Path(export_dir)
        self._logger = logger
        self._entries: list[IndexEntry] = []

    @property
    def root(self) -> Path:
        return self._dir

    @property
    def path(self) -> Path:
        """Where the manifest file lives."""
        return self._dir / INDEX_FILE_NAME

    @property
    def entries(self) -> list[IndexEntry]:
        return list(self._entries)

    @property
    def links(self) -> set[str]:
        """The links already in the manifest - a run skips exactly these."""
        return {entry.link for entry in self._entries if entry.link}

    def path_for(self, entry: IndexEntry) -> Path:
        """The entry's markdown file: export/<source>/<file>.md."""
        return self._dir / entry.source / f"{entry.file}.md"

    # ------------------------------------------------------------------ load and save

    def load(self) -> None:
        """Replace the in-memory list with what index.json holds.

        A missing manifest is an empty index, not an error; an unreadable or
        malformed one raises IndexFormatError.
        """
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            self._entries = []
            return
        except OSError as error:
            raise IndexFormatError(f"cannot read {self.path}: {error}") from error
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise IndexFormatError(f"{self.path} is not valid JSON: {error}") from error
        if not isinstance(data, list):
            raise IndexFormatError(f"{self.path} must contain a JSON array of articles")
        self._entries = [_parse_entry(index, entry) for index, entry in enumerate(data)]

    def add(self, item: ArticleRef, file: str) -> None:
        """Record one new article. This is where the feed's date becomes UTC."""
        if item.published is None:
            raise ValueError(f"item {item.title!r} has no publish date for the index")
        self._entries.append(
            IndexEntry(
                title=item.title,
                source=item.source.slug,
                link=item.link,
                file=file,
                published=item.published.astimezone(UTC),
            )
        )

    def set_entries(self, entries: list[IndexEntry]) -> None:
        self._entries = list(entries)

    def save(self) -> bool:
        """Rewrite the whole manifest - once per run, after all scraping is done.

        A write failure is reported, not raised (same rule as ArticleSaver):
        the caller decides what the half-completed run means.
        """
        payload = [
            {
                "title": entry.title,
                "source": entry.source,
                "link": entry.link,
                "file": entry.file,
                "pubDate": entry.published_utc_iso,
            }
            for entry in self._entries
        ]
        try:
            self._dir.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
        except OSError as error:
            if self._logger is not None:
                self._logger.error(f"could not write {self.path}: {error}")
            return False
        return True

    # ---------------------------------------------------------------------- orphans

    def unindexed_markdown(self) -> list[Path]:
        """Every file under export/ that the manifest does not list as an article.

        The manifest names its articles 'export/<source>/<file>.md'; anything
        else on disk - a stray .txt, a half-written leftover - is an orphan
        too, so nothing under export/ can hide from 'list --orphans' and
        'remove --orphans'. A file called index.json is the manifest itself
        and never an orphan.
        """
        if not self._dir.is_dir():
            return []
        known = {self.path_for(entry) for entry in self._entries}
        return sorted(
            path
            for path in self._dir.rglob("*")
            if path.is_file() and path not in known and path.name != INDEX_FILE_NAME
        )


def _parse_entry(index: int, entry: object) -> IndexEntry:
    if not isinstance(entry, dict):
        raise IndexFormatError(f"index entry {index} is not an object")
    missing = [key for key in _ENTRY_KEYS if key not in entry]
    if missing:
        raise IndexFormatError(
            f"index entry {index} is missing " + ", ".join(f"'{key}'" for key in missing))
    source = str(entry["source"])
    if not _SLUG_PATTERN.match(source):
        raise IndexFormatError(
            f"index entry {index} has source {source!r}, which is not a feed slug - "
            f"it could point outside the export tree")
    file = str(entry["file"])
    if not _FILE_PATTERN.match(file):
        raise IndexFormatError(
            f"index entry {index} has file {file!r}, which is not a plain file name - "
            f"it could point outside the export tree")
    return IndexEntry(
        title=str(entry["title"]),
        source=source,
        link=str(entry["link"]),
        file=file,
        published=_parse_utc(entry["pubDate"]),
    )


def _parse_utc(raw: object) -> datetime:
    if not isinstance(raw, str):
        raise IndexFormatError(f"pubDate {raw!r} is not a string")
    try:
        moment = datetime.fromisoformat(raw)
    except ValueError as error:
        raise IndexFormatError(f"pubDate {raw!r} is not ISO-8601: {error}") from error
    if moment.tzinfo is None:
        raise IndexFormatError(f"pubDate {raw!r} carries no timezone")
    return moment.astimezone(UTC)

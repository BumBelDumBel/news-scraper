"""Reading config.json, filtering feeds and downloading/parsing their RSS feeds.

Two feed shapes are supported, because config.json mixes them: RSS 2.0
(``<item>``, RFC-822 ``pubDate``, ``<link>`` text - tagesschau, NDR) and Atom
(``<entry>``, ISO-8601 dates, ``<link href=...>`` - computerbase).

A date is read as written: its own offset is preserved through parsing, and
nothing here converts it. The one conversion happens where an article is
stored, in ArticleIndex, which keeps the publish time as UTC.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import TYPE_CHECKING
from xml.etree import ElementTree

from src.cli import Selection
from src.fetcher import Fetcher, FetchError
from src.naming import slug as feed_slug

if TYPE_CHECKING:  # only needed for the constructor annotation
    from src.logger import Logger

ATOM = "{http://www.w3.org/2005/Atom}"
REQUIRED_KEYS = ("name", "id", "lang", "category", "link")


class ConfigError(Exception):
    """config.json is missing, malformed or incomplete - fatal for the run."""


class UnknownIdError(Exception):
    """An ``-o`` id is not present in config.json - fatal for the run."""


class FeedLoadError(Exception):
    """A single feed could not be downloaded or parsed - skip just that feed."""


@dataclass(frozen=True)
class FeedSource:
    """One entry of config.json."""

    name: str
    id: str
    lang: str
    category: tuple[str, ...]
    link: str

    @property
    def slug(self) -> str:
        """Folder name and scraper module name."""
        return feed_slug(self.name)


@dataclass(frozen=True)
class ArticleRef:
    """One item of a feed: enough to name a file and to fetch the page.

    ``published`` is kept in the timezone the feed states - it is never
    converted to UTC or to the local time of the machine.
    """

    title: str
    link: str
    published: datetime | None
    source: FeedSource


@dataclass
class FeedContents:
    """A parsed feed: where it came from and what it holds."""

    source: FeedSource
    items: list[ArticleRef] = field(default_factory=list)


class RssReader:
    """Config loading, feed selection and feed parsing."""

    def __init__(self, fetcher: Fetcher, logger: Logger | None = None) -> None:
        self._fetcher = fetcher
        self._logger = logger

    # ------------------------------------------------------------------ config

    def read_config(self, path: Path) -> list[FeedSource]:
        try:
            raw = path.read_text(encoding="utf-8")
        except OSError as error:
            raise ConfigError(f"cannot read config file {path}: {error}") from error
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as error:
            raise ConfigError(f"config file {path} is not valid JSON: {error}") from error

        if not isinstance(data, list):
            raise ConfigError(f"config file {path} must contain a JSON array of feeds")
        if not data:
            raise ConfigError(f"config file {path} contains no feeds")

        sources: list[FeedSource] = []
        seen_ids: set[str] = set()
        for index, entry in enumerate(data):
            source = self._parse_config_entry(index, entry)
            if source.id.lower() in seen_ids:
                raise ConfigError(f"config entry {index} duplicates feed id {source.id!r}")
            seen_ids.add(source.id.lower())
            sources.append(source)
        return sources

    @staticmethod
    def _parse_config_entry(index: int, entry: object) -> FeedSource:
        if not isinstance(entry, dict):
            raise ConfigError(f"config entry {index} is not an object")
        missing = [key for key in REQUIRED_KEYS if key not in entry]
        if missing:
            raise ConfigError(
                f"config entry {index} ({entry.get('name', '?')}) is missing "
                + ", ".join(f"'{key}'" for key in missing)
            )
        category = entry["category"]
        if isinstance(category, str):
            category = [category]
        if not isinstance(category, list) or not all(isinstance(c, str) for c in category):
            raise ConfigError(f"config entry {index}: 'category' must be a list of strings")
        return FeedSource(
            name=str(entry["name"]),
            id=str(entry["id"]),
            lang=str(entry["lang"]),
            category=tuple(c.strip().lower() for c in category),
            link=str(entry["link"]).strip(),
        )

    # --------------------------------------------------------------- selection

    def select(self, sources: list[FeedSource], selection: Selection) -> list[FeedSource]:
        """Apply every given filter (AND), keeping config order.

        Ids are a closed vocabulary read from the config, so an unknown id
        aborts. Languages and categories are open vocabularies: an unmatched
        value simply selects nothing.
        """
        known = [source.id for source in sources]
        for wanted in selection.ids:
            if all(wanted != source.id.lower() for source in sources):
                raise UnknownIdError(
                    f"'{wanted}' is not a valid id - known ids: " + ", ".join(known)
                )

        def matches(source: FeedSource) -> bool:
            if selection.ids and source.id.lower() not in selection.ids:
                return False
            if selection.languages and source.lang.strip().lower() not in selection.languages:
                return False
            if selection.categories:
                return bool(set(source.category) & set(selection.categories))
            return True

        return [source for source in sources if matches(source)]

    # ------------------------------------------------------------------- feeds

    def load_feed(self, source: FeedSource) -> FeedContents:
        """Download and parse one feed; raise FeedLoadError if that fails."""
        try:
            payload = self._fetcher.get(source.link)
        except FetchError as error:
            raise FeedLoadError(str(error)) from error
        try:
            root = ElementTree.fromstring(payload)
        except ElementTree.ParseError as error:
            raise FeedLoadError(f"feed {source.link} is not well-formed XML: {error}") from error

        entries = root.findall(".//item") or root.findall(f".//{ATOM}entry")
        if not entries:
            raise FeedLoadError(f"feed {source.link} contains no items")

        items = [self._parse_entry_tag(source, entry) for entry in entries]
        return FeedContents(source=source, items=items)

    def _parse_entry_tag(self, source: FeedSource, entry: ElementTree.Element) -> ArticleRef:
        title = _text(entry, "title") or _text(entry, f"{ATOM}title") or ""
        link = (_text(entry, "link") or _text(entry, f"{ATOM}link")
                or _attr(entry, f"{ATOM}link", "href"))
        published = _parse_date(
            _text(entry, "pubDate")
            or _text(entry, f"{ATOM}published")
            or _text(entry, f"{ATOM}updated")
            or _text(entry, "{http://purl.org/dc/elements/1.1/}date")
        )
        return ArticleRef(title=title.strip(), link=(link or "").strip(),
                          published=published, source=source)


def _text(entry: ElementTree.Element, tag: str) -> str | None:
    child = entry.find(tag)
    return child.text if child is not None else None


def _attr(entry: ElementTree.Element, tag: str, attribute: str) -> str | None:
    child = entry.find(tag)
    return child.get(attribute) if child is not None else None


def _parse_date(raw: str | None) -> datetime | None:
    """Accept RFC-822 (RSS) and ISO-8601 (Atom); None when unusable."""
    if not raw:
        return None
    value = raw.strip()
    try:
        return parsedate_to_datetime(value)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None

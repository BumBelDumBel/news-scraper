"""Turning a feed item into a file name and writing the markdown to disk.

File name: ``YYYY-MM-DD hh-mm <article-id>.md`` inside ``export/<feed slug>/``,
where the id is the base64-derived token from naming.article_id. ':' is illegal
in Windows file names, hence the dash in the time part.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from src.naming import file_stem
from src.rss_reader import ArticleRef

if TYPE_CHECKING:  # only needed for the constructor annotation
    from src.logger import Logger


class ArticleSaver:
    """Owns the export directory layout."""

    def __init__(self, root: Path, logger: Logger | None = None) -> None:
        self._root = Path(root)
        self._logger = logger

    @property
    def root(self) -> Path:
        return self._root

    def path_for(self, item: ArticleRef) -> Path:
        """Target path, computable from feed metadata alone (no fetch needed)."""
        if item.published is None:
            raise ValueError(f"item {item.title!r} has no publish date to build a name from")
        return self._root / item.source.slug / f"{file_stem(item.published, item.title)}.md"

    def exists(self, path: Path) -> bool:
        return path.exists()

    def save(self, path: Path, markdown: str) -> bool:
        """Write UTF-8. An existing file is skipped; failures are reported, not raised."""
        if self.exists(path):
            if self._logger is not None:
                self._logger.debug(f"file already exists, skipping: {path.name}")
            return False
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(markdown, encoding="utf-8")
        except OSError as error:
            if self._logger is not None:
                self._logger.error(f"could not write {path}: {error}")
            return False
        return True

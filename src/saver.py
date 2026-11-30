"""Writing the scraped markdown to ``export/<feed slug>/<uuid>.md``.

File names carry no information: every article gets a fresh uuid from
``id_factory`` (a real uuid4 in production, a fixed sequence in tests), and the
real metadata lives in export/index.json. Knowing which links are already saved
is ArticleIndex's job, so the saver never consults the disk.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import uuid4

from src.rss_reader import ArticleRef

if TYPE_CHECKING:  # only needed for the constructor annotation
    from src.logger import Logger


def new_uuid_name() -> str:
    return str(uuid4())


class ArticleSaver:
    """Owns the export directory layout."""

    def __init__(self, root: Path, logger: Logger | None = None,
                 id_factory: Callable[[], str] = new_uuid_name) -> None:
        self._root = Path(root)
        self._logger = logger
        self._id_factory = id_factory

    @property
    def root(self) -> Path:
        return self._root

    def path_for(self, item: ArticleRef) -> Path:
        """A fresh target path: the id is drawn when the file is named."""
        return self._root / item.source.slug / f"{self._id_factory()}.md"

    def save(self, path: Path, markdown: str) -> bool:
        """Write UTF-8; failures are reported, not raised."""
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(markdown, encoding="utf-8")
        except OSError as error:
            if self._logger is not None:
                self._logger.error(f"could not write {path}: {error}")
            return False
        return True

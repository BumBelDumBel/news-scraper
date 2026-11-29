"""Convert a site's article container into plain markdown blocks.

The vision keeps only paragraphs and the headlines h1-h3; everything else -
lists, tables, quotes, captions, navigation, teasers, share buttons - is
dropped. This module owns that rule once, the individual scrapers only supply
which container, which junk subtrees and which text patterns belong to their
site.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from bs4 import BeautifulSoup
from bs4.element import Tag

from src.naming import normalised_title

#: h1-h3 become markdown headings, h4 and deeper are flattened to text.
BLOCK_TAGS = ("p", "h1", "h2", "h3", "h4", "h5", "h6")
HEADING_MARK = {"h1": "#", "h2": "##", "h3": "###"}
_NEVER_KEPT_TAGS = ("script", "style", "noscript", "svg", "template")
#: Soft hyphens and zero-width marks would otherwise show up as gaps in words.
_INVISIBLE = str.maketrans({"\u00ad": "", "\u200b": "", "\ufeff": ""})


@dataclass(frozen=True)
class Block:
    """One markdown element: a paragraph or a heading."""

    text: str
    heading_level: int | None = None

    def to_markdown(self) -> str:
        if self.heading_level is None:
            return self.text
        return f"{HEADING_MARK['h' + str(self.heading_level)]} {self.text}"


class ArticleExtractor:
    """Picks the text blocks of an article container, in document order.

    A block is kept when it is a direct child of the container (the article
    body is a flat list of paragraphs and headings on the supported sites) or
    when it matches one of ``extra_selectors``. Subtrees matching
    ``drop_selectors`` are removed before the walk, which is how teasers,
    bylines and cookie/promo boxes disappear. ``drop_text_patterns`` handles the
    leftovers that carry clean article markup but are metadata by content - a
    block is dropped when its whole text matches one of them.
    """

    def __init__(self, container_selector: str,
                 block_tags: tuple[str, ...] = BLOCK_TAGS,
                 extra_selectors: tuple[str, ...] = (),
                 drop_selectors: tuple[str, ...] = (),
                 drop_text_patterns: tuple[str, ...] = ()) -> None:
        self._container_selector = container_selector
        self._block_tags = tuple(block_tags)
        self._extra_selectors = tuple(extra_selectors)
        self._drop_selectors = tuple(drop_selectors)
        self._drop_text = tuple(re.compile(pattern, re.IGNORECASE)
                                for pattern in drop_text_patterns)

    def find_container(self, soup: BeautifulSoup) -> Tag | None:
        return soup.select_one(self._container_selector)

    def blocks(self, container: Tag) -> list[Block]:
        """Collect the kept blocks; removes junk from *container* in the process.

        The junk removal uses ``decompose()``, so the tree handed in is modified.
        The base scraper relies on that and still reads its own links afterwards,
        which works because nothing it needs sits inside the article container.
        """
        for tag_name in _NEVER_KEPT_TAGS:
            for tag in container.find_all(tag_name):
                tag.decompose()
        for selector in self._drop_selectors:
            for tag in container.select(selector):
                tag.decompose()
        # A line break separates words; without this, get_text("") glues them.
        for br in container.find_all("br"):
            br.replace_with(" ")

        keep = {id(tag) for selector in self._extra_selectors for tag in container.select(selector)}
        found: list[Block] = []
        for tag in container.descendants:
            if not isinstance(tag, Tag) or tag.name not in self._block_tags:
                continue
            if id(tag) not in keep and tag.parent is not container:
                continue
            block = self._make_block(tag)
            if block is not None:
                found.append(block)
        return found

    @staticmethod
    def to_markdown(blocks: list[Block], title: str) -> str:
        parts = [f"# {normalised_title(title)}"]
        parts.extend(block.to_markdown() for block in blocks)
        return "\n\n".join(parts) + "\n"

    def _make_block(self, tag: Tag) -> Block | None:
        # get_text("") keeps inline markup invisible without inserting spaces in
        # the middle of words, which get_text(" ") does at every <span>/<a>.
        # strip=True must stay off get_text here: it strips *each* text node,
        # which glues "selbstverständlich " + <strong>kostenlos</strong> together.
        text = tag.get_text("")
        text = re.sub(r"\s+", " ", text).strip().translate(_INVISIBLE)
        if not text:
            return None
        if any(pattern.fullmatch(text) for pattern in self._drop_text):
            return None
        if tag.name in HEADING_MARK:
            return Block(text=text, heading_level=int(tag.name[1]))
        return Block(text=text)

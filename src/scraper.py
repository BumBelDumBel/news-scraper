"""The interface every website scraper implements.

A concrete scraper only states *where* its article lives (container selector),
what belongs to the body (``extra_block_selectors``), what is site chrome
(``drop_selectors``) and which pages hold no article at all by design
``non_article_selectors``). Downloading, parsing and markdown conversion
happen here.

A site that splits one article over several pages sets ``next_page_selector``
(and ``max_pages``); the walk here then follows the ``rel="next"`` chain and
appends every continuation page to the same document, stopping at the last
page, at a page already seen and at ``max_pages``. A page whose next-page link
is broken counts as one failed article; the rest of the feed is unaffected.
"""

from __future__ import annotations

from abc import ABC
from typing import ClassVar
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.fetcher import Fetcher, FetchError
from src.html_to_markdown import BLOCK_TAGS, ArticleExtractor, Block
from src.rss_reader import ArticleRef

HTML_PARSER = "html.parser"


class ScrapeError(Exception):
    """One article could not be scraped; the run continues with the next one."""


class SkipItem(Exception):
    """The linked page carries no article text on purpose (video, audio, gallery).

    Not a failure: the markdown rules drop images, videos and audio anyway, so
    such an item is reported as info and is not counted as an article failure.
    """


class ArticleScraper(ABC):
    """Base class binding a feed slug to a scraping implementation."""

    #: Lower-cased feed name from config.json ('Tagesschau' -> 'tagesschau').
    slug: ClassVar[str] = ""
    #: CSS selector of the element that holds the article body.
    container_selector: ClassVar[str] = ""
    #: Tags kept as blocks; h1-h3 become headings, h4 and deeper plain text.
    block_tags: ClassVar[tuple[str, ...]] = BLOCK_TAGS
    #: Body blocks that are not a direct child of the container.
    extra_block_selectors: ClassVar[tuple[str, ...]] = ()
    #: Subtrees to remove: navigation, teasers, bylines, share boxes, ...
    drop_selectors: ClassVar[tuple[str, ...]] = ()
    #: Whole blocks to remove when their text is metadata (source footer,
    #: quote attribution) even though the markup looks like article text.
    drop_text_patterns: ClassVar[tuple[str, ...]] = ()
    #: Pages that are media presentations rather than articles.
    non_article_selectors: ClassVar[tuple[str, ...]] = ()
    #: Some sites present galleries without any <article> element at all.
    missing_article_element_is_non_article: ClassVar[bool] = False
    #: Selector of the "next page" link, set only by sites that split one article
    #: over several pages (ComputerBase tests). Empty means: one page is the article.
    next_page_selector: ClassVar[str] = ""
    #: Guard against a site whose pagination links circle back to themselves.
    max_pages: ClassVar[int] = 20

    def __init__(self, fetcher: Fetcher) -> None:
        self._fetcher = fetcher

    def scrape(self, item: ArticleRef) -> str:
        """Return the markdown of one article, continuation pages included.

        Raises SkipItem when the page holds no article text by design, and
        ScrapeError when a genuine article could not be read.
        """
        soup = self._download(item.link)
        if self._is_non_article(soup):
            raise SkipItem(f"no article text on this page (video/audio/gallery): {item.link}")
        blocks = self.extract_blocks(soup)
        blocks.extend(self._follow_pages(item.link, soup))
        if not blocks:
            raise ScrapeError(f"no article text found at {item.link}")
        return ArticleExtractor.to_markdown(blocks, item.title)

    def _follow_pages(self, first_url: str, soup: BeautifulSoup) -> list[Block]:
        """Body blocks of every further page of a multi-page article.

        The links are followed one after the other (ComputerBase marks them with
        rel="next"); the walk stops at the last page, at an already visited URL
        and after ``max_pages`` requests.
        """
        if not self.next_page_selector:
            return []
        collected: list[Block] = []
        current = first_url
        visited = {self._normalise(first_url)}
        while len(visited) < self.max_pages:
            following = self._next_page_url(soup, current)
            if following is None or self._normalise(following) in visited:
                break
            visited.add(self._normalise(following))
            soup = self._download(following)
            collected.extend(self.extract_blocks(soup))
            current = following
        return collected

    def _next_page_url(self, soup: BeautifulSoup, current: str) -> str | None:
        link = soup.select_one(self.next_page_selector)
        href = str(link.get("href") or "").strip() if link is not None else ""
        return urljoin(current, href) if href else None

    @staticmethod
    def _normalise(url: str) -> str:
        return url.split("#", 1)[0].rstrip("/")

    def _download(self, url: str) -> BeautifulSoup:
        try:
            payload = self._fetcher.get(url)
        except FetchError as error:
            raise ScrapeError(str(error)) from error
        return BeautifulSoup(payload, HTML_PARSER)

    def _is_non_article(self, soup: BeautifulSoup) -> bool:
        if any(soup.select_one(selector) for selector in self.non_article_selectors):
            return True
        return self.missing_article_element_is_non_article and soup.find("article") is None

    def extract_blocks(self, soup: BeautifulSoup) -> list[Block]:
        """Body blocks of one page. Removes site junk from that page's tree."""
        extractor = self._extractor()
        container = extractor.find_container(soup)
        if container is None:
            raise ScrapeError(f"no article container '{self.container_selector}' on this page")
        return extractor.blocks(container)

    def _extractor(self) -> ArticleExtractor:
        return ArticleExtractor(
            container_selector=self.container_selector,
            block_tags=self.block_tags,
            extra_selectors=self.extra_block_selectors,
            drop_selectors=self.drop_selectors,
            drop_text_patterns=self.drop_text_patterns,
        )

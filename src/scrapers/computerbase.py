"""ComputerBase (computerbase.de).

Layout, verified against live pages: the article body is
``<div class="article-view__content">`` - a direct child of
``<article class="article-view">`` - whose paragraphs are
``p.text-p.text-width`` and whose subheads are ``h2.text-h2`` and
``h3.text-h3``. The byline (``header.article-view__header``), the tags and the
share bar (``footer.article-view__footer``) sit outside that container, so they
are never reached.

Inside the container the site inserts its own junk: the ad slots
(``div.article-view__rectangle``, ``div.article-view__below-content-ad``), the
"Anzeige"/deal shoutbox and the embedded-content, download and glossary boxes
(all tagged ``div.text-asset``), the images/polls/video players (``figure``) and
the "Inhaltsverzeichnis" box.

Unlike tagesschau and NDR, long ComputerBase articles are split over several
pages (``.../seite-2``, linked with ``rel="next"``), so the base class is told
to follow those links: a benchmark test spans up to eight pages, most of which
hold tables only - which the markdown rules drop anyway - plus their headings
and lead paragraphs.

A burst of around fifty requests in a row is answered with HTTP 429; the fetcher
waits out the site's own ``Retry-After`` before its single retry (see
``src/fetcher.py``), which turns a throttled run into zero failures.
"""

from __future__ import annotations

from typing import ClassVar

from src.scraper import ArticleScraper


class ComputerBaseScraper(ArticleScraper):
    slug: ClassVar[str] = "computerbase"
    container_selector: ClassVar[str] = "div.article-view__content"
    extra_block_selectors: ClassVar[tuple[str, ...]] = (
        "p.text-p",       # paragraphs nested in update notes or text columns
        "h2.text-h2",
        "h3.text-h3",
    )
    drop_selectors: ClassVar[tuple[str, ...]] = (
        "div.article-view__toc-container",   # "Inhaltsverzeichnis" box
        "div.article-view__rectangle",       # empty ad slot
        "div.article-view__below-content-ad",
        "div.text-asset",                    # deal box, embeds, download/glossary boxes
        "div.shoutbox-container",            # "Black Friday Tech Deals [Anzeige]" shoutbox
        "figure",                            # images, polls, video players
        "table",                             # measurement tables
        "ul",                                # bullet lists inside the body
        "blockquote",
    )
    #: Every split article links its continuation with rel="next"; the longest
    #: benchmark test observed so far spans eight pages.
    next_page_selector: ClassVar[str] = 'a[rel~="next"]'
    max_pages: ClassVar[int] = 20
    #: The ad-blocker / ComputerBase-Pro plea is a plain body paragraph with the
    #: normal paragraph class, so no selector can reach it.
    drop_text_patterns: ClassVar[tuple[str, ...]] = (
        r"Dieser Artikel war interessant.*Werbeblocker.*",
        r"Mehr zum Thema Anzeigen auf ComputerBase\.?",
    )

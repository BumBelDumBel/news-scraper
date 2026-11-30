"""NDR (ndr.de).

Layout, verified against live pages: the article lives in
``<article class="articlepage">`` with bare ``<p>`` paragraphs and
``<h2 id=...>`` subheads as direct children; the lead paragraph is
``p.preface`` inside ``header.articlehead``. Everything nested deeper is site
chrome: the "Mehr Nachrichten" teaser list (``.contentbox.list``), the
"Dieses Thema im Programm" box (``.relatedbroadcast``), the keyword box
(``.tagbox``), the WhatsApp promo, share box and the Stand/date line.

Roughly half of the feed items are video, audio or gallery pages rather than
articles; they are reported as non-articles, and because a skipped item leaves
nothing on disk, those pages are fetched again on every run. NDR also publishes
promo *articles* - "NDR Niedersachsen auf WhatsApp: Abonniere die News aus
deiner Region" - whose whole body is promo copy; those are real articles and are
saved as they come.
"""

from __future__ import annotations

from typing import ClassVar

from src.scraper import ArticleScraper


class NdrScraper(ArticleScraper):
    slug: ClassVar[str] = "ndr"
    container_selector: ClassVar[str] = "article.articlepage"
    extra_block_selectors: ClassVar[tuple[str, ...]] = (
        "p.preface",
    )
    drop_selectors: ClassVar[tuple[str, ...]] = (
        "div.contentbox.list",     # related news teasers
        "div.relatedbroadcast",    # "Dieses Thema im Programm"
        "div.tagbox",              # Schlagwoerter
        "nav.sharebox",
        "div.logo-divider",
        "div.heroelement",         # header image
        "div.lastchanged",         # Stand: <date>
        "div.ardplayer-stage",     # embedded audio/video players
        "figure",
        "picture",
        "figcaption",
    )
    #: 24 of the 84 items in the current Niedersachsen feed are video pages,
    #: 5 are audio pages and 12 are picture galleries without an <article>
    #: element - none of them holds article text, which the markdown rules drop.
    non_article_selectors: ClassVar[tuple[str, ...]] = (
        "article.videopage",
        "article.audiopage",
    )
    missing_article_element_is_non_article: ClassVar[bool] = True

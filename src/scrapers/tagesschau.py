"""Tagesschau (tagesschau.de).

Layout, verified against live pages: the article lives in
``<article class="container content-wrapper__group">``; body paragraphs are
``p.textabsatz`` and subheads ``h2.meldung__subhead`` as direct children, the
lead paragraph sits in ``p.article-head__shorttext``. Byline, related-article
teasers, the "Thema im Programm" footer and the share row are all inside
``div.copytext-element-wrapper`` / ``.teaser-absatz`` / ``.meldungsfooter``.
The two-part ``<h1>`` is not used - the RSS title names the file and heads the
document instead.
"""

from __future__ import annotations

from typing import ClassVar

from src.scraper import ArticleScraper


class TagesschauScraper(ArticleScraper):
    slug: ClassVar[str] = "tagesschau"
    container_selector: ClassVar[str] = "article.content-wrapper__group"
    extra_block_selectors: ClassVar[tuple[str, ...]] = (
        "p.textabsatz",
        "h2.meldung__subhead",
        "h3.meldung__subhead",
        "p.article-head__shorttext",
    )
    drop_selectors: ClassVar[tuple[str, ...]] = (
        "div.copytext-element-wrapper",  # byline + related-article teasers
        "div.teaser-absatz",
        "div.teaser-absatz__teaserinfo",
        "div.meldungsfooter",            # programme notes, share buttons
        "div.article-head__media",
        "div.ard-player-teaser",         # embedded video/audio players
        "figure",
        "picture",
        "figcaption",
    )
    #: Some metadata is markup-clean article text: the "Unsere Quellen" subhead,
    #: the broadcast source line and quote attributions like
    #: "Manuel Atug, Sicherheitsexperte" are ordinary p/h2 elements.
    drop_text_patterns: ClassVar[tuple[str, ...]] = (
        r"unsere quellen:?",
        r"(sendung|quelle|quellen|moderation|redaktion|autorin|autor):.*",
        r"[a-zäöüß][\wäöüß.-]* [a-zäöüß][\wäöüß.-]*, [^,]{2,40}",
    )

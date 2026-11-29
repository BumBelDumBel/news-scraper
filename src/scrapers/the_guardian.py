"""The Guardian (theguardian.com/world).

The feed is RSS 2.0 with a teaser in ``description``, so the article page has
to be read. On the page the body is the one ``div`` whose class name contains
``article-body``; the site's CSS class names are generated hashes, so the class
is matched as a substring and the paragraph elements inside it are only reached
by tag name - they are direct children of that container.

Everything the site puts between body paragraphs is an ``<aside>``-like island:
figures and their captions, the "More on" related-article blocks, newsletter
sign-up boxes and embedded polls are all ``<gu-island>`` or ``<figure>``
elements. Live blogs (``.../live/...``) carry no article body at all - their
text is a stream of dated updates - so they are reported as non-articles.
"""

from __future__ import annotations

from typing import ClassVar

from src.scraper import ArticleScraper


class TheGuardianScraper(ArticleScraper):
    slug: ClassVar[str] = "the_guardian"
    #: The generated class names carry no stable word, so the container is
    #: recognised by the one class name that does.
    container_selector: ClassVar[str] = "div[class*='article-body']"
    drop_selectors: ClassVar[tuple[str, ...]] = (
        "figure",                     # images, captions, video players
        "gu-island",                  # related articles, newsletter boxes, polls
        "div[class*='inline-message']",
        "footer",
        "table",
        "ul",
        "ol",
        "blockquote",                 # pull quotes: body text repeated as decoration
    )
    non_article_selectors: ClassVar[tuple[str, ...]] = (
        "div[class*='liveblog']",     # rolling updates, not one article
    )
    drop_text_patterns: ClassVar[tuple[str, ...]] = (
        r"skip past newsletter promotion.*",
        r"View image in fullscreen",
    )

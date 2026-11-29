"""Scraper registry and the shared base-class behaviour."""

import pytest

from src.rss_reader import FeedSource
from src.scraper import ArticleScraper, ScrapeError, SkipItem
from src.scrapers import known_slugs, scraper_class
from src.scrapers.ndr import NdrScraper
from src.scrapers.tagesschau import TagesschauScraper
from test.helpers import StubFetcher, fixture_bytes, make_item, make_source

ARTICLE_HTML = fixture_bytes("ndr_article_2.html")
LINK = "https://example.invalid/page"


class TestRegistry:
    def test_every_configured_feed_has_an_implementation(self):
        assert set(known_slugs()) >= {"tagesschau", "ndr", "computerbase"}

    def test_a_feed_without_a_module_still_has_no_scraper(self):
        # The pre-flight stop in main.py depends on this staying None.
        assert scraper_class("spiegel_online") is None

    def test_the_config_name_becomes_the_module_lookup_key(self):
        assert scraper_class(make_source(name="Tagesschau").slug) is TagesschauScraper
        assert scraper_class(make_source(name="NDR").slug) is NdrScraper

    def test_an_unknown_slug_simply_has_no_scraper(self):
        assert scraper_class("heise") is None


class TestBaseClass:
    def test_a_page_without_the_container_raises_scrape_error(self):
        class EmptyScraper(ArticleScraper):
            slug = "empty"
            container_selector = "article#absent"

        scraper = EmptyScraper(StubFetcher({LINK: ARTICLE_HTML}))
        with pytest.raises(ScrapeError, match="no article container"):
            scraper.scrape(make_item(link=LINK))

    def test_a_container_without_any_body_block_raises_scrape_error(self):
        class EmptyBodyScraper(ArticleScraper):
            slug = "empty-body"
            container_selector = "article"

        scraper = EmptyBodyScraper(StubFetcher({LINK: b"<html><body><article></article></body></html>"}))
        with pytest.raises(ScrapeError, match="no article text found"):
            scraper.scrape(make_item(link=LINK))

    def test_a_selector_free_page_counts_as_non_article_only_when_declared(self):
        class GalleryScraper(ArticleScraper):
            slug = "gallery"
            container_selector = "article.gallery"
            missing_article_element_is_non_article = True

        scraper = GalleryScraper(StubFetcher({LINK: b"<html><body><div>galerie</div></body></html>"}))
        with pytest.raises(SkipItem):
            scraper.scrape(make_item(link=LINK))

    def test_non_article_markers_win_over_the_container_search(self):
        scraper = NdrScraper(StubFetcher({LINK: fixture_bytes("media_page_sample.html")}))
        with pytest.raises(SkipItem):
            scraper.scrape(make_item(link=LINK, source=make_source(name="NDR")))


def _split_page(text: str, next_href: str | None = None) -> bytes:
    link = f'<a rel="next prerender" href="{next_href}">Nächste Seite</a>' if next_href else ""
    return (f'<html><body><div class="article-view__content">'
            f'<p>{text}</p>{link}</div></body></html>').encode()


class TestPagination:
    class SplitScraper(ArticleScraper):
        slug = "split"
        container_selector = "div.article-view__content"
        next_page_selector = 'a[rel~="next"]'

    class OnePageScraper(ArticleScraper):
        slug = "one-page"
        container_selector = "div.article-view__content"

    P1 = "https://example.invalid/artikel/test/"
    P2 = "https://example.invalid/artikel/test/seite-2"

    def test_a_site_without_next_page_selector_requests_exactly_one_page(self):
        fetcher = StubFetcher({LINK: _split_page("einzig", "seite-2")})
        body = self.OnePageScraper(fetcher).scrape(make_item(link=LINK))
        assert "einzig" in body and "seite-2" not in fetcher.requested

    def test_relative_next_links_are_resolved_against_the_current_page(self):
        fetcher = StubFetcher({self.P1: _split_page("erste seite", "seite-2"),
                               self.P2: _split_page("zweite seite")})
        body = self.SplitScraper(fetcher).scrape(make_item(link=self.P1))
        assert fetcher.requested == [self.P1, self.P2]
        assert "erste seite" in body and "zweite seite" in body

    def test_pages_are_appended_in_reading_order(self):
        fetcher = StubFetcher({self.P1: _split_page("AAA", "seite-2"),
                               self.P2: _split_page("BBB", "seite-3"),
                               "https://example.invalid/artikel/test/seite-3": _split_page("CCC")})
        body = self.SplitScraper(fetcher).scrape(make_item(link=self.P1))
        assert body.index("AAA") < body.index("BBB") < body.index("CCC")

    def test_paging_that_links_back_stops_instead_of_looping(self):
        fetcher = StubFetcher({self.P1: _split_page("eins", "seite-2"),
                               self.P2: _split_page("zwei", "../test/")})
        body = self.SplitScraper(fetcher).scrape(make_item(link=self.P1))
        assert fetcher.requested == [self.P1, self.P2]
        assert "eins" in body and "zwei" in body

    def test_a_long_chain_is_cut_off_at_max_pages(self):
        class Shallow(self.SplitScraper):
            max_pages = 4

        chain = {f"{self.P1}seite-{n}": _split_page(f"text-{n}", f"{self.P1}seite-{n + 1}")
                 for n in range(1, 40)}
        chain[self.P1] = _split_page("start", f"{self.P1}seite-1")
        fetcher = StubFetcher(chain)
        body = Shallow(fetcher).scrape(make_item(link=self.P1))
        assert len(fetcher.requested) == 4
        assert "text-3" in body and "text-4" not in body

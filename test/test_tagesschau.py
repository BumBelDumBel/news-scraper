"""The tagesschau scraper against saved pages - never the network."""

import pytest

from src.scraper import ScrapeError
from src.scrapers.tagesschau import TagesschauScraper
from test.helpers import StubFetcher, fixture_bytes, make_item, render

SUBHEAD_LINK = "https://www.tagesschau.de/ausland/europa/georgien-proteste-172.html"
BYLINE_LINK = "https://www.tagesschau.de/kultur/beach-boys-mike-love-gestorben-100.html"
NDR_PAGE = "https://www.ndr.de/nachrichten/niedersachsen/irgendein-artikel-1.html"

PAGES = {
    SUBHEAD_LINK: fixture_bytes("tagesschau_article_0.html"),
    BYLINE_LINK: fixture_bytes("tagesschau_article_2.html"),
    NDR_PAGE: fixture_bytes("ndr_article_2.html"),
}


def tagesschau(link: str, title: str = "TITEL AUS DEM RSS-FEED") -> str:
    return render(TagesschauScraper, link, PAGES, title)


class TestTagesschau:
    def test_document_opens_with_the_feed_title_not_the_page_headline(self):
        body = tagesschau(SUBHEAD_LINK)
        assert body.splitlines()[0] == "# TITEL AUS DEM RSS-FEED"
        assert not any(line.startswith("# Protest in Georgien") for line in body.splitlines())

    def test_body_and_subheads_are_present(self):
        body = tagesschau(SUBHEAD_LINK)
        assert "Zehntausende auf den Freiheitsplatz im Herzen von Tiflis" in body
        assert "## Zweiter Jahrestag" in body
        assert '## "Das ist eine autoritäre Diktatur"' in body

    def test_teasers_byline_and_site_chrome_are_gone(self):
        body = tagesschau(SUBHEAD_LINK)
        for junk in ("Thema im Programm", "Mehr zum Thema", "Von Stephan Laack",
                     "Ein Ergebnis voller Zweifel", "Untermenü", "Facebook", "WhatsApp",
                     "@context", "schema.org", "Suchbegriff"):
            assert junk not in body, junk

    def test_metadata_paragraphs_are_dropped(self):
        body = tagesschau(BYLINE_LINK)
        assert "Mike Love ist tot" in body
        assert '## "Ein unglaubliches Leben"' in body
        assert "Sendung:" not in body
        assert "Unsere Quellen" not in body

    def test_inline_tags_never_glue_words_or_double_spaces(self):
        body = tagesschau(BYLINE_LINK)
        assert "  " not in body.replace("\n", "")
        assert "1960er-Jahren" in body

    def test_a_foreign_page_shape_is_a_scrape_error(self):
        with pytest.raises(ScrapeError, match="no article container"):
            tagesschau(NDR_PAGE)

    def test_an_unreachable_page_is_a_scrape_error(self):
        scraper = TagesschauScraper(StubFetcher(PAGES, failing=(SUBHEAD_LINK,)))
        with pytest.raises(ScrapeError):
            scraper.scrape(make_item(link=SUBHEAD_LINK))

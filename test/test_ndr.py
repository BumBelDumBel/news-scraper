"""The ndr scraper against saved pages - never the network."""

import pytest

from src.scraper import SkipItem
from src.scrapers.ndr import NdrScraper
from test.helpers import fixture_bytes, render

ARTICLE_LINK = "https://www.ndr.de/nachrichten/niedersachsen/was-chinesen-sich-vom-weihnachtsmann-in-himmelreich-wuenschen,himmelreich-102.html"
DELEGATION_LINK = "https://www.ndr.de/nachrichten/niedersachsen/lies-nach-wirtschaftsreise-haben-in-indien-fuer-niedersachsen-geworben,indienreise-100.html"
VIDEO_LINK = "https://ndr.example/video-only"

PAGES = {
    ARTICLE_LINK: fixture_bytes("ndr_article_0.html"),
    DELEGATION_LINK: fixture_bytes("ndr_article_2.html"),
    VIDEO_LINK: fixture_bytes("media_page_sample.html"),
}


def ndr(link: str, title: str = "TITEL AUS DEM RSS-FEED") -> str:
    return render(NdrScraper, link, PAGES, title)


class TestNdr:
    def test_lead_paragraph_and_subheads_are_kept(self):
        body = ndr(DELEGATION_LINK)
        assert "Niedersachsens Ministerpräsident Olaf Lies ist am Samstag" in body
        assert "## Einladung zur Hannover Messe" in body

    def test_list_items_are_not_article_text(self):
        body = ndr(DELEGATION_LINK)
        assert "## Die Delegation besuchte Standorte folgender Unternehmen:" in body
        assert "Škoda Auto Volkswagen India" not in body

    def test_site_chrome_is_gone(self):
        body = ndr(ARTICLE_LINK)
        for junk in ("Stand:", "Schlagwörter", "Beitrag teilen", "Dieses Thema im Programm",
                     "Mehr Nachrichten aus Niedersachsen", "WhatsApp", "Untermenü"):
            assert junk not in body, junk

    def test_umlauts_survive_the_whole_pipeline(self):
        body = ndr(ARTICLE_LINK)
        assert "Neustadt am Rübenberge" in body
        assert "Wünsche" in body

    def test_media_pages_are_skipped_instead_of_failing(self):
        with pytest.raises(SkipItem, match="no article text on this page"):
            ndr(VIDEO_LINK)

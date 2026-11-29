"""The Guardian (theguardian.com): teaser feed, hashed class names, islands."""

from datetime import timedelta

import pytest

from src.rss_reader import RssReader
from src.scrapers import scraper_class
from src.scrapers.the_guardian import TheGuardianScraper
from test.helpers import StubFetcher, fixture_bytes, make_item, make_source

FEED_URL = "https://www.theguardian.com/world/rss"
MARA = ("https://www.theguardian.com/world/2026/nov/27/mad-about-mara-the-diy-dance-"
        "movement-helping-young-nigerians-escape-the-daily-grind")
GUATEMALA = ("https://www.theguardian.com/world/2026/nov/28/"
             "guatemala-climate-crisis-trump-deportation-crackdown")
VICTORIA = ("https://www.theguardian.com/australia-news/2026/nov/29/coffee-office-and-"
            "photos-with-the-police-commissioner-jess-wilson-straight-to-work-after-"
            "victorian-election-win")
LIVE = ("https://www.theguardian.com/politics/live/2026/nov/29/labour-bbc-iplayer-"
        "licence-fee-netflix-disney-amazon-prime-education-misinformation-curriculum-"
        "latest-news-updates")

PAGES = {
    FEED_URL: fixture_bytes("the_guardian_feed.xml"),
    MARA: fixture_bytes("the_guardian_article_0.html"),
    GUATEMALA: fixture_bytes("the_guardian_article_7.html"),
    VICTORIA: fixture_bytes("the_guardian_article_18.html"),
    LIVE: fixture_bytes("the_guardian_live_0.html"),
}


def _source():
    return make_source(name="The Guardian", id="guardian", lang="en",
                       category=("world",), link=FEED_URL)


def scrape(link: str, title: str = "TITEL AUS DEM FEED") -> str:
    return TheGuardianScraper(StubFetcher(PAGES)).scrape(
        make_item(title=title, link=link, source=_source()))


class TestFeed:
    def test_the_rss_feed_is_parsed_and_keeps_gmt(self):
        feed = RssReader(StubFetcher(PAGES)).load_feed(_source())
        assert len(feed.items) == 45
        first = feed.items[0]
        assert first.title.startswith("Mad about mara")
        assert first.published is not None
        assert first.published.strftime("%Y-%m-%d %H-%M") == "2026-11-27 06-00"
        assert first.published.utcoffset() == timedelta(0)

    def test_the_registry_finds_the_implementation(self):
        assert scraper_class("the_guardian") is TheGuardianScraper
        assert _source().slug == "the_guardian"


class TestArticleBody:
    def test_document_opens_with_the_title_from_the_feed(self):
        assert scrape(MARA).splitlines()[0] == "# TITEL AUS DEM FEED"

    def test_paragraphs_are_kept_in_document_order(self):
        body = scrape(MARA)
        assert body.index("As a student in the central Nigerian city of Ilorin") < \
               body.index("Awobajo is proud of his former wards")
        assert len(body) > 4000

    def test_the_long_report_keeps_all_its_paragraphs(self):
        body = scrape(GUATEMALA)
        assert "The small plots of farmland in Caparrosa" in body
        assert "collective strength" in body
        assert len(body) > 15000

    def test_subheads_become_level_two_headings(self):
        assert "## Sewage fight" in scrape(VICTORIA)

    def test_related_article_and_newsletter_islands_are_gone(self):
        body = scrape(MARA)
        assert "Sign up to Sleeve Notes" not in body
        assert "Read more" not in body
        assert "View image in fullscreen" not in body

    def test_pull_quotes_do_not_duplicate_a_paragraph(self):
        for link in (MARA, GUATEMALA, VICTORIA):
            paragraphs = [line for line in scrape(link).splitlines()
                          if line and not line.startswith("#")]
            assert len(paragraphs) == len(set(paragraphs)), link

    def test_typographic_quotes_survive(self):
        body = scrape(MARA)
        assert "“Being proud is an understatement,”" in body
        assert "they’ve become" in body

    def test_no_list_or_table_markup_is_produced(self):
        body = scrape(GUATEMALA)
        assert "\n|" not in body and "\n- " not in body and "* " not in body


class TestLiveBlog:
    def test_a_live_blog_is_a_non_article_not_a_failure(self):
        from src.scraper import SkipItem
        with pytest.raises(SkipItem):
            scrape(LIVE)

"""The computerbase.de scraper: Atom feed, junk boxes, split articles."""

from datetime import timedelta

import pytest

from src.rss_reader import RssReader
from src.scrapers import scraper_class
from src.scrapers.computerbase import ComputerBaseScraper
from test.helpers import StubFetcher, fixture_bytes, make_item, make_source

FEED_URL = "https://www.computerbase.de/rss/news.xml"
TESTARTICLE = "https://www.computerbase.de/artikel/smart-home/echo-studio-home-kamera-echo-dot-test.100369/"
SHORTNEWS = "https://www.computerbase.de/news/prozessoren/delid-heat-mate-thermal-grizzly-bringt-cpus-in-den-backofen.100577/"
SPLIT1 = "https://www.computerbase.de/artikel/grafikkarten/radeon-rx-9070-xt-geforce-rtx-5070-ti-benchmark-2026.100412/"
SPLIT2 = SPLIT1 + "seite-2"
SPLIT3 = SPLIT1 + "seite-3"

#: The real test article continues to seite-8. The last page of a split article
#: is simply a page without a rel="next" link, and that ending is what this
#: synthetic page stands in for - the two pages before it are the real download.
LAST_PAGE = ('<html><body><div class="article-view__content">'
             '<h2 class="text-h2">Fazit</h2>'
             '<p class="text-p">Die RX 9070 XT schlägt sich gut.</p>'
             '</div></body></html>').encode()

PAGES = {
    FEED_URL: fixture_bytes("computerbase_feed.xml"),
    TESTARTICLE: fixture_bytes("computerbase_article_1.html"),
    SHORTNEWS: fixture_bytes("computerbase_article_8.html"),
    SPLIT1: fixture_bytes("computerbase_multipage_0.html"),
    SPLIT2: fixture_bytes("computerbase_multipage_1.html"),
    SPLIT3: LAST_PAGE,
}


def _source():
    return make_source(name="ComputerBase", id="cb", lang="de",
                       category=("tech", "gaming"), link=FEED_URL)


def scrape(link: str, pages=None, title: str = "TITEL AUS DEM FEED") -> str:
    fetcher = StubFetcher(pages if pages is not None else PAGES)
    return ComputerBaseScraper(fetcher).scrape(make_item(title=title, link=link, source=_source()))


class TestFeed:
    def test_the_atom_feed_is_parsed_with_the_feeds_own_offsets(self):
        feed = RssReader(StubFetcher(PAGES)).load_feed(_source())
        assert len(feed.items) == 50
        first = feed.items[0]
        assert first.title.startswith("Intels Gamer-CPU für 2028")
        assert first.link.endswith(".100582/")
        assert first.published is not None
        assert first.published.strftime("%Y-%m-%d %H-%M") == "2026-11-29 13-30"
        assert first.published.utcoffset() == timedelta(hours=1)

    def test_the_registry_finds_the_implementation(self):
        assert scraper_class("computerbase") is ComputerBaseScraper


class TestShortNewsItem:
    def test_document_opens_with_the_title_from_the_feed(self):
        assert scrape(SHORTNEWS).splitlines()[0] == "# TITEL AUS DEM FEED"

    def test_paragraphs_and_subheads_are_kept(self):
        body = scrape(SHORTNEWS)
        assert "Thermal Grizzly ein etwas anderes Backrezept" in body
        assert "übernimmt die Schwerkraft" in body
        assert "## Die Mikrowelle bleibt aus" in body

    def test_the_ad_box_and_the_pro_plea_are_gone(self):
        body = scrape(SHORTNEWS)
        assert "deaktivierte Werbeblocker" not in body
        assert "ComputerBase Pro" not in body

    def test_the_deal_shoutbox_is_dropped_even_when_it_uses_body_paragraphs(self):
        # In the current markup the shoutbox holds no <p>, so it would vanish by
        # accident; the selector is what makes it robust against a relaunch.
        page = (b'<html><body><div class="article-view__content">'
                b'<p class="text-p">Echter Artikeltext.</p>'
                b'<div class="shoutbox-container">'
                b'<p class="text-p">Black Friday Tech Deals [Anzeige] - bis zu 65 % sparen</p>'
                b'</div></body></html>')
        body = scrape(TESTARTICLE, pages={TESTARTICLE: page})
        assert "Echter Artikeltext." in body
        assert "Black Friday" not in body

    def test_inline_markup_is_flattened_without_gluing_words(self):
        body = scrape(SHORTNEWS)
        assert "  " not in body.replace("\n", "")
        assert "Delid-Heat-Mate" in body


class TestLongTestArticle:
    def test_the_table_of_contents_box_is_dropped_but_its_headings_survive(self):
        body = scrape(TESTARTICLE)
        assert "Inhaltsverzeichnis" not in body
        assert "## Das ist neu am Echo Studio mit Home-Kamera" in body
        assert "### Echo Dot erstmals mit Smart-Home-Hub" in body

    def test_figures_and_benchmark_tables_leave_nothing_behind(self):
        body = scrape(TESTARTICLE)
        assert "Bildstrecke" not in body
        assert "\n|" not in body
        assert "| ---" not in body

    def test_the_ad_blocker_plea_goes_although_it_is_an_ordinary_paragraph(self):
        body = scrape(TESTARTICLE)
        assert "deaktivierte Werbeblocker" not in body
        assert "Mehr zum Thema Anzeigen" not in body

    def test_prices_in_real_body_paragraphs_stay(self):
        body = scrape(TESTARTICLE)
        assert "Der Echo Studio mit Home-Kamera kostet 259,99 Euro" in body

    def test_the_body_arrives_in_document_order(self):
        body = scrape(TESTARTICLE)
        assert body.index("Amazon bohrt die Funktionen") < body.index("## Fazit")
        assert len(body) > 8000


class TestSplitArticle:
    def test_the_continuation_pages_are_followed_and_appended(self):
        body = scrape(SPLIT1)
        assert "Die Radeon RX 9070 XT ist die beliebteste Grafikkarte" in body
        assert "Auf dieser Seite finden sich die Performance-Ratings" in body
        assert "## Benchmarks in Ultra HD" in body
        assert "## Fazit" in body and "Die RX 9070 XT schlägt sich gut." in body

    def test_only_the_linked_pages_are_requested(self):
        fetcher = StubFetcher(PAGES)
        ComputerBaseScraper(fetcher).scrape(make_item(title="TITEL", link=SPLIT1, source=_source()))
        assert fetcher.requested == [SPLIT1, SPLIT2, SPLIT3]

    def test_headings_of_every_page_keep_their_level(self):
        body = scrape(SPLIT1)
        assert "## Die RX 9070 XT ist die mit Abstand beliebteste Grafikkarte der Leser" in body
        assert "### RX 9070 XT & RTX 5070 Ti im Benchmark mit neuen Spielen" in body
        assert "## Benchmarks in WQHD" in body

    def test_a_broken_continuation_link_fails_that_article_only(self):
        with pytest.raises(Exception, match="no page prepared for"):
            scrape(SPLIT1, pages={SPLIT1: PAGES[SPLIT1]})

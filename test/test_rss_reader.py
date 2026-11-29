"""RssReader: config validation, filter semantics, RSS 2.0 and Atom parsing."""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from src.cli import Selection
from src.rss_reader import (ConfigError, FeedLoadError, RssReader, UnknownIdError)
from test.helpers import StubFetcher, fixture_bytes, make_source

CONFIG = [
    {"name": "ComputerBase", "id": "cb", "lang": "de",
     "category": ["tech", "gaming"], "link": "https://example.invalid/cb.xml"},
    {"name": "Tagesschau", "id": "ts", "lang": "de",
     "category": ["politics"], "link": "https://example.invalid/ts.xml"},
    {"name": "NDR", "id": "ndr", "lang": "de",
     "category": ["local"], "link": "https://example.invalid/ndr.xml"},
    {"name": "Le Monde", "id": "lm", "lang": "fr",
     "category": ["politics", "world"], "link": "https://example.invalid/lm.xml"},
]


@pytest.fixture
def config_file(tmp_path) -> Path:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(CONFIG), encoding="utf-8")
    return path


def reader_with(pages=None, failing=()) -> RssReader:
    return RssReader(StubFetcher(pages, failing))


class TestConfig:
    def test_reads_every_entry(self, config_file):
        sources = reader_with().read_config(config_file)
        assert [s.id for s in sources] == ["cb", "ts", "ndr", "lm"]
        assert sources[0].category == ("tech", "gaming")
        assert sources[0].slug == "computerbase"

    def test_a_bare_array_is_expected(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text('{"feeds": []}', encoding="utf-8")
        with pytest.raises(ConfigError, match="must contain a JSON array"):
            reader_with().read_config(path)

    def test_missing_file_is_fatal(self, tmp_path):
        with pytest.raises(ConfigError, match="cannot read config file"):
            reader_with().read_config(tmp_path / "absent.json")

    def test_broken_json_is_fatal(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text('[{"name": "X";}]', encoding="utf-8")
        with pytest.raises(ConfigError, match="not valid JSON"):
            reader_with().read_config(path)

    def test_empty_config_is_fatal(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text("[]", encoding="utf-8")
        with pytest.raises(ConfigError, match="contains no feeds"):
            reader_with().read_config(path)

    @pytest.mark.parametrize("entry, message", [
        ({"name": "No Id", "lang": "de", "category": ["x"], "link": "l"}, "missing 'id'"),
        ({"name": "No Link", "id": "nl", "lang": "de", "category": ["x"]}, "missing 'link'"),
    ])
    def test_required_keys(self, tmp_path, entry, message):
        path = tmp_path / "config.json"
        path.write_text(json.dumps([entry]), encoding="utf-8")
        with pytest.raises(ConfigError, match=message):
            reader_with().read_config(path)

    def test_category_must_be_a_list_of_strings(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text(json.dumps([dict(CONFIG[1], category={"a": 1})]), encoding="utf-8")
        with pytest.raises(ConfigError, match="must be a list of strings"):
            reader_with().read_config(path)

    def test_duplicate_ids_are_fatal(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text(json.dumps([CONFIG[1], dict(CONFIG[1], name="Andere")]), encoding="utf-8")
        with pytest.raises(ConfigError, match="duplicates feed id"):
            reader_with().read_config(path)

    def test_surrounding_whitespace_in_a_link_is_trimmed(self, tmp_path):
        path = tmp_path / "config.json"
        path.write_text(json.dumps([dict(CONFIG[2], link="  https://example.invalid/x.xml ")]),
                        encoding="utf-8")
        assert reader_with().read_config(path)[0].link == "https://example.invalid/x.xml"


class TestSelect:
    def sources(self, config_file):
        return reader_with().read_config(config_file)

    def test_all_selects_everything(self, config_file):
        assert len(self.select(config_file, Selection(all_feeds=True))) == 4

    def test_only_ids(self, config_file):
        chosen = self.select(config_file, Selection(ids=("ts", "ndr")))
        assert [s.id for s in chosen] == ["ts", "ndr"]

    def test_language(self, config_file):
        assert [s.id for s in self.select(config_file, Selection(languages=("fr",)))] == ["lm"]

    def test_category_is_an_or_inside_the_flag(self, config_file):
        chosen = self.select(config_file, Selection(categories=("gaming", "world")))
        assert [s.id for s in chosen] == ["cb", "lm"]

    def test_filters_combine_with_and(self, config_file):
        # German AND tech: ComputerBase only - not Le Monde (world/fr), not Tagesschau.
        assert [s.id for s in self.select(config_file,
                                          Selection(languages=("de",), categories=("tech",)))] == ["cb"]
        assert self.select(config_file,
                           Selection(languages=("fr",), categories=("tech",))) == []
        # ids AND category: NDR is 'local', so it drops out.
        assert [s.id for s in self.select(config_file,
                                          Selection(ids=("ts", "ndr"), categories=("politics",)))] == ["ts"]

    def test_all_is_the_neutral_element(self, config_file):
        both = self.select(config_file, Selection(all_feeds=True, languages=("de",)))
        only = self.select(config_file, Selection(languages=("de",)))
        assert [s.id for s in both] == [s.id for s in only]

    def test_unknown_id_aborts_with_the_known_ids(self, config_file):
        with pytest.raises(UnknownIdError, match="'es' is not a valid id - known ids: cb, ts, ndr, lm"):
            self.select(config_file, Selection(ids=("es",)))

    def test_id_matching_uses_the_ids_as_they_stand_in_the_config(self, config_file):
        # Cli._split_values lower-cases what the user typed, so '-o TS' arrives here as 'ts'.
        assert [s.id for s in self.select(config_file, Selection(ids=("ts",)))] == ["ts"]
        with pytest.raises(UnknownIdError, match="'TS' is not a valid id"):
            self.select(config_file, Selection(ids=("TS",)))

    def select(self, config_file, selection):
        return reader_with().select(self.sources(config_file), selection)


class TestFeedParsing:
    def test_rss2_fixture_items(self):
        source = make_source(link="https://www.tagesschau.de/feeds.xml")
        reader = reader_with({"https://www.tagesschau.de/feeds.xml": fixture_bytes("tagesschau_feed.xml")})
        feed = reader.load_feed(source)
        assert len(feed.items) == 40
        first = feed.items[0]
        assert first.title == "Zehntausende protestieren in Georgien gegen Annäherung an Russland"
        assert first.link.startswith("https://www.tagesschau.de/")
        assert first.published is not None

    def test_the_timezone_of_the_feed_is_kept(self):
        source = make_source(link="https://www.tagesschau.de/feeds.xml")
        reader = reader_with({"https://www.tagesschau.de/feeds.xml": fixture_bytes("tagesschau_feed.xml")})
        first = reader.load_feed(source).items[0]
        assert first.published is not None
        assert first.published.strftime("%Y-%m-%d %H-%M") == "2026-11-29 10-14"
        assert first.published.utcoffset() == timedelta(hours=1)

    def test_atom_fixture_items(self):
        source = make_source(name="ComputerBase", id="cb", link="https://example.invalid/cb.xml")
        reader = reader_with({"https://example.invalid/cb.xml": fixture_bytes("atom_sample.xml")})
        feed = reader.load_feed(source)
        assert [i.title for i in feed.items] == ["Erster Eintrag mit Umlaut ö",
                                                 "Zweiter Eintrag ohne Datum"]
        assert feed.items[0].link == "https://example.invalid/atom/1"
        assert feed.items[0].published == datetime(2026, 11, 28, 21, 22,
                                                   tzinfo=timezone(timedelta(hours=1)))

    def test_an_item_without_a_date_stays_unnamed(self):
        source = make_source(link="https://example.invalid/cb.xml")
        reader = reader_with({"https://example.invalid/cb.xml": fixture_bytes("atom_sample.xml")})
        assert reader.load_feed(source).items[1].published is None

    def test_a_broken_feed_is_reported_per_feed(self):
        source = make_source(link="https://example.invalid/broken.xml")
        reader = reader_with({"https://example.invalid/broken.xml": b"<rss><item>"})
        with pytest.raises(FeedLoadError, match="not well-formed XML"):
            reader.load_feed(source)

    def test_a_feed_without_items_is_reported(self):
        source = make_source(link="https://example.invalid/empty.xml")
        reader = reader_with({"https://example.invalid/empty.xml": b"<rss><channel></channel></rss>"})
        with pytest.raises(FeedLoadError, match="contains no items"):
            reader.load_feed(source)

    def test_an_unreachable_feed_is_reported(self):
        source = make_source(link="https://example.invalid/down.xml")
        reader = reader_with(failing=("https://example.invalid/down.xml",))
        with pytest.raises(FeedLoadError, match="unreachable"):
            reader.load_feed(source)


from datetime import timedelta  # noqa: E402  (used above in a test)

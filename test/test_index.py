"""The manifest: round trip, validation, UTC dates and orphan detection."""

import json
import os
import stat
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone
from io import StringIO

import pytest

from src.index import ArticleIndex, IndexFormatError
from src.logger import Logger
from test.helpers import CET, make_item, make_source


@pytest.fixture
def index(tmp_path) -> ArticleIndex:
    return ArticleIndex(tmp_path / "export")


def write_manifest(index: ArticleIndex, payload) -> None:
    text = payload if isinstance(payload, str) else json.dumps(payload)
    index.root.mkdir(parents=True, exist_ok=True)
    index.path.write_text(text, encoding="utf-8")


class TestRoundTrip:
    def test_add_and_save_then_load_gives_the_same_entries_back(self, index):
        item = make_item(title="Erste Meldung", link="https://example.invalid/a1",
                         published=datetime(2026, 11, 28, 17, 30, tzinfo=CET))
        index.add(item, "e06d28a0-6200-4513-9ff9-e5442d57c58c")
        index.save()
        again = ArticleIndex(index.root)
        again.load()
        assert again.entries == index.entries

    def test_the_saved_shape_matches_the_agreed_keys(self, index):
        item = make_item(title="Erste Meldung", link="https://example.invalid/a1",
                         published=datetime(2026, 11, 28, 17, 30, tzinfo=CET),
                         source=make_source(name="Tagesschau"))
        index.add(item, "uuid-1")
        index.save()
        data = json.loads(index.path.read_text(encoding="utf-8"))
        assert data == [
            {
                "title": "Erste Meldung",
                "source": "tagesschau",
                "link": "https://example.invalid/a1",
                "file": "uuid-1",
                "pubDate": "2026-11-28T16:30:00Z",
            }
        ]

    def test_a_feed_offset_is_converted_to_utc_on_the_way_in(self, index):
        ces = timezone(timedelta(hours=2))
        index.add(make_item(published=datetime(2026, 6, 28, 17, 30, tzinfo=ces)), "uuid-1")
        entry = index.entries[0]
        assert entry.published == datetime(2026, 6, 28, 15, 30, tzinfo=UTC)
        assert entry.published_utc_iso == "2026-06-28T15:30:00Z"

    def test_the_entry_order_is_kept_because_position_is_identity(self, index):
        for n in range(3):
            index.add(make_item(title=f"T{n}", link=f"https://example.invalid/{n}"), f"uuid-{n}")
        index.save()
        again = ArticleIndex(index.root)
        again.load()
        assert [e.file for e in again.entries] == ["uuid-0", "uuid-1", "uuid-2"]

    def test_a_missing_manifest_is_an_empty_index(self, index):
        index.load()
        assert index.entries == []
        assert index.links == set()

    def test_non_ascii_titles_survive_the_round_trip_readable(self, index):
        index.add(make_item(title="Grüße, Straße"), "uuid-1")
        index.save()
        assert "ü" in index.path.read_text(encoding="utf-8")
        again = ArticleIndex(index.root)
        again.load()
        assert again.entries[0].title == "Grüße, Straße"


class TestLinksAndPaths:
    def test_links_are_the_dedup_vocabulary(self, index):
        index.add(make_item(link="https://example.invalid/a1"), "uuid-1")
        index.add(make_item(link="https://example.invalid/a2"), "uuid-2")
        assert index.links == {"https://example.invalid/a1", "https://example.invalid/a2"}

    def test_an_entry_without_a_link_is_not_a_dedup_key(self, index):
        index.add(make_item(link=""), "uuid-1")
        assert index.links == set()

    def test_the_path_is_export_source_file_md(self, index):
        index.add(make_item(source=make_source(name="Spiegel Online")), "uuid-1")
        entry = index.entries[0]
        path = index.path_for(entry)
        assert path == index.root / "spiegel_online" / "uuid-1.md"

    def test_an_item_without_a_date_cannot_be_recorded(self, index):
        with pytest.raises(ValueError):
            index.add(replace(make_item(), published=None), "uuid-1")


class TestValidation:
    def test_a_malformed_manifest_raises(self, index):
        write_manifest(index, "{not json")
        with pytest.raises(IndexFormatError, match="not valid JSON"):
            index.load()

    def test_a_manifest_that_is_not_an_array_raises(self, index):
        write_manifest(index, {"title": "one article"})
        with pytest.raises(IndexFormatError, match="JSON array"):
            index.load()

    @pytest.mark.parametrize("entry", [
        {"title": "t", "source": "s", "link": "l", "file": "f"},
        {"title": "t", "source": "s", "link": "l", "pubDate": "2026-11-28T16:30:00Z"},
        "just a string",
    ])
    def test_an_entry_must_carry_every_key(self, index, entry):
        write_manifest(index, [entry])
        with pytest.raises(IndexFormatError):
            index.load()

    @pytest.mark.parametrize("pub_date", ["not a date", "28.11.2026", "2026-11-28T16:30:00"])
    def test_pubDate_must_be_ISO_8601_with_a_timezone(self, index, pub_date):
        write_manifest(index, [{"title": "t", "source": "s", "link": "l", "file": "f",
                                "pubDate": pub_date}])
        with pytest.raises(IndexFormatError, match="pubDate"):
            index.load()

    def test_a_stored_offset_is_normalised_to_utc(self, index):
        write_manifest(index, [{"title": "t", "source": "s", "link": "l", "file": "f",
                                "pubDate": "2026-11-28T17:30:00+01:00"}])
        index.load()
        assert index.entries[0].published_utc_iso == "2026-11-28T16:30:00Z"


class TestPathSafety:
    """source and file are joined into paths - the load step keeps them inside export/."""

    @pytest.mark.parametrize("source", [
        "..", "../escape", "a/b", "a\\b", "Upper", "a b", "a.b", "",
    ])
    def test_the_source_must_be_a_plain_feed_slug(self, index, source):
        write_manifest(index, [{"title": "t", "source": source, "link": "l", "file": "f",
                                "pubDate": "2026-11-28T16:30:00Z"}])
        with pytest.raises(IndexFormatError, match="not a feed slug"):
            index.load()

    @pytest.mark.parametrize("file", [
        "..", "../evil", "a/b", "a\\b", "name.md", "a b", "",
    ])
    def test_the_file_must_be_a_plain_name_without_dots(self, index, file):
        write_manifest(index, [{"title": "t", "source": "tagesschau", "link": "l", "file": file,
                                "pubDate": "2026-11-28T16:30:00Z"}])
        with pytest.raises(IndexFormatError, match="not a plain file name"):
            index.load()

    def test_ordinary_slugs_and_uuids_pass(self, index):
        write_manifest(index, [
            {"title": "t", "source": "spiegel_online", "link": "l",
             "file": "e06d28a0-6200-4513-9ff9-e5442d57c58c",
             "pubDate": "2026-11-28T16:30:00Z"},
        ])
        index.load()
        assert index.entries[0].source == "spiegel_online"


class TestOrphans:
    def test_files_not_listed_in_the_manifest_are_orphans(self, index):
        index.add(make_item(), "uuid-1")
        folder = index.root / "tagesschau"
        folder.mkdir(parents=True)
        (folder / "uuid-1.md").write_text("indexed", encoding="utf-8")
        (folder / "2026-11-26 09-30 VFNNQy1GYWJy.md").write_text("orphan", encoding="utf-8")
        orphans = index.unindexed_markdown()
        assert [p.name for p in orphans] == ["2026-11-26 09-30 VFNNQy1GYWJy.md"]

    def test_orphans_span_every_feed_folder_and_come_sorted(self, index):
        for slug in ("ndr", "tagesschau"):
            folder = index.root / slug
            folder.mkdir(parents=True)
            (folder / f"{slug}.md").write_text("x", encoding="utf-8")
        orphans = index.unindexed_markdown()
        assert [p.name for p in orphans] == ["ndr.md", "tagesschau.md"]

    def test_a_non_markdown_sibling_is_an_orphan_too(self, index):
        folder = index.root / "tagesschau"
        folder.mkdir(parents=True)
        (folder / "notes.txt").write_text("x", encoding="utf-8")
        index.save()
        assert [p.name for p in index.unindexed_markdown()] == ["notes.txt"]

    def test_a_stray_at_the_export_root_counts_but_the_manifest_never(self, index):
        index.root.mkdir(parents=True)
        (index.root / "readme.txt").write_text("x", encoding="utf-8")
        index.save()
        assert [p.name for p in index.unindexed_markdown()] == ["readme.txt"]

    def test_no_export_folder_at_all_means_no_orphans(self, index):
        assert index.unindexed_markdown() == []


class TestSaveFailure:
    def test_a_blocked_manifest_write_is_reported_not_raised(self, index):
        index.add(make_item(), "uuid-1")
        assert index.save() is True
        buffer = StringIO()
        logger = Logger(stream=buffer, colour=False)
        os.chmod(index.path, stat.S_IREAD)
        try:
            assert ArticleIndex(index.root, logger).save() is False
        finally:
            os.chmod(index.path, stat.S_IWRITE | stat.S_IREAD)
        assert "could not write" in buffer.getvalue()

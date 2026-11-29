"""Saver: export layout, skip-if-exists and write failures."""

from io import StringIO
from pathlib import Path

import pytest

from src.logger import Logger
from src.saver import ArticleSaver
from test.helpers import make_item, make_source


@pytest.fixture
def saver(tmp_path) -> ArticleSaver:
    return ArticleSaver(tmp_path / "export", Logger(stream=StringIO()))


class TestPathFor:
    def test_folder_is_the_feed_slug_and_file_the_stem(self, saver):
        item = make_item(title="Tagesschau", source=make_source(name="Spiegel Online"))
        path = saver.path_for(item)
        assert path.parent.name == "spiegel_online"
        assert path.name == "2026-11-28 17-30 VGFnZXNzY2hh.md"

    def test_umlauts_in_the_feed_name_reach_the_folder(self, saver):
        path = saver.path_for(make_item(source=make_source(name="Süddeutsche")))
        assert path.parent.name == "suddeutsche"

    def test_an_item_without_a_date_cannot_be_named(self, saver):
        from dataclasses import replace
        with pytest.raises(ValueError):
            saver.path_for(replace(make_item(), published=None))


class TestSave:
    def test_creates_the_folder_and_writes_utf8(self, saver, tmp_path):
        item = make_item(title="Beach-Boys-Mitgründer Mike Love ist tot")
        path = saver.path_for(item)
        assert saver.save(path, "# Titel\n\nGrüße, Straße, 85 Jahre.\n") is True
        assert path.read_text(encoding="utf-8").startswith("# Titel")
        assert "ü" in path.read_text(encoding="utf-8")

    def test_an_existing_file_is_skipped_not_overwritten(self, saver):
        item = make_item(title="Tagesschau")
        path = saver.path_for(item)
        assert saver.save(path, "erste version\n") is True
        assert saver.save(path, "zweite version\n") is False
        assert path.read_text(encoding="utf-8") == "erste version\n"

    def test_exists_reports_what_is_on_disk(self, saver):
        path = saver.path_for(make_item())
        assert saver.exists(path) is False
        saver.save(path, "x\n")
        assert saver.exists(path) is True

    def test_a_write_failure_is_reported_and_not_raised(self, tmp_path):
        blocked = tmp_path / "blocked"
        blocked.write_text("this file is in the way of the folder", encoding="utf-8")
        logger = Logger(stream=None)
        saver = ArticleSaver(blocked, logger)
        path = saver.path_for(make_item())
        assert path.parent == blocked / "tagesschau"
        assert saver.save(path, "text\n") is False

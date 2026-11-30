"""Saver: export layout, fresh uuid names and write failures."""

from io import StringIO
from uuid import UUID

import pytest

from src.logger import Logger
from src.saver import ArticleSaver
from test.helpers import make_item, make_source


@pytest.fixture
def saver(tmp_path) -> ArticleSaver:
    ids = iter(["uuid-1", "uuid-2", "uuid-3"])
    return ArticleSaver(tmp_path / "export", Logger(stream=StringIO()),
                        id_factory=lambda: next(ids))


class TestPathFor:
    def test_folder_is_the_feed_slug_and_file_the_factory_value(self, saver):
        item = make_item(title="Tagesschau", source=make_source(name="Spiegel Online"))
        path = saver.path_for(item)
        assert path.parent.name == "spiegel_online"
        assert path.name == "uuid-1.md"

    def test_umlauts_in_the_feed_name_reach_the_folder(self, saver):
        path = saver.path_for(make_item(source=make_source(name="Süddeutsche")))
        assert path.parent.name == "suddeutsche"

    def test_two_draws_never_name_the_same_file(self, saver):
        first = saver.path_for(make_item())
        second = saver.path_for(make_item())
        assert first != second

    def test_the_default_factory_gives_uuid4_names(self, tmp_path):
        path = ArticleSaver(tmp_path / "export").path_for(make_item())
        assert UUID(path.stem).version == 4


class TestSave:
    def test_creates_the_folder_and_writes_utf8(self, saver):
        item = make_item(title="Beach-Boys-Mitgründer Mike Love ist tot")
        path = saver.path_for(item)
        assert saver.save(path, "# Titel\n\nGrüße, Straße, 85 Jahre.\n") is True
        assert path.read_text(encoding="utf-8").startswith("# Titel")
        assert "ü" in path.read_text(encoding="utf-8")

    def test_a_write_failure_is_reported_and_not_raised(self, tmp_path):
        blocked = tmp_path / "blocked"
        blocked.write_text("this file is in the way of the folder", encoding="utf-8")
        logger = Logger(stream=None)
        saver = ArticleSaver(blocked, logger)
        path = saver.path_for(make_item())
        assert path.parent == blocked / "tagesschau"
        assert saver.save(path, "text\n") is False

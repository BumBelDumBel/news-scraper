"""The MCP tool layer: JSON answers from the index, argv answers from the pipeline.

Offline throughout: read tools run against a temporary export tree and config,
and the two rejected-call tests fail at argparse - before any filesystem or
network work. The regressions guard the two hangs this task found: SystemExit
lost in the anyio thread bridge (test_scrape...) and the mcp CLI's exec-without
-sys.modules loading of this very file (test_mcp_cli_loads...).
"""

import importlib.util
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from mcp.server.mcpserver.exceptions import ToolError

import mcp_server

FRESH = datetime.now(UTC)
OLD = FRESH - timedelta(hours=48)


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds").replace("+00:00", "Z")


CONFIG = [
    {"name": "NDR", "id": "ndr", "lang": "de", "category": ["local"],
     "link": "https://example.invalid/ndr.xml"},
    {"name": "Tagesschau", "id": "ts", "lang": "de", "category": ["politics"],
     "link": "https://example.invalid/ts.xml"},
]

ENTRIES = [
    {"title": "Frisch", "source": "ndr", "link": "https://example.invalid/1",
     "file": "aaa1", "pubDate": iso(FRESH)},
    {"title": "Alt", "source": "ts", "link": "https://example.invalid/2",
     "file": "bbb2", "pubDate": iso(OLD)},
]


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A two-article export tree and a config, wired into mcp_server."""
    export = tmp_path / "export"
    for entry in ENTRIES:
        folder = export / entry["source"]
        folder.mkdir(parents=True)
        (folder / f"{entry['file']}.md").write_text(f"# {entry['title']}\n\nText.\n",
                                                    encoding="utf-8")
    (export / "ndr" / "ghost.md").write_text("# orphan\n", encoding="utf-8")
    (export / "index.json").write_text(json.dumps(ENTRIES), encoding="utf-8")
    config = tmp_path / "config.json"
    config.write_text(json.dumps(CONFIG), encoding="utf-8")
    monkeypatch.setattr(mcp_server, "EXPORT_DIR", export)
    monkeypatch.setattr(mcp_server, "CONFIG_PATH", config)
    return export


@pytest.fixture(autouse=True)
def wired_tree(tree):
    """Wire the temporary export tree and config into every test here."""
    return tree


@pytest.fixture
def anyio_backend():
    return "asyncio"


class _NoProgress:
    """Stand-in for the injected Context: swallows the heartbeat ticks."""

    async def report_progress(self, _progress=0.0, total=None, message=None) -> None:
        pass


# --------------------------------------------------------------------- argv

def test_argv_renders_the_cli_flags():
    argv = mcp_server._argv("scrape", verbose=True, all=True, only=["ts", "ndr"])
    assert argv == ["-v", "scrape", "--all", "--only", "ts ndr"]
    assert mcp_server._argv("remove", verbose=False, hours=24) == ["remove", "--hours", "24"]
    assert mcp_server._argv("get", verbose=False, indexes=[0, 3]) == ["get", "0", "3"]


# -------------------------------------------------------------- list/get/...

def test_list_rows_are_structured_articles():
    rows = mcp_server.list_articles()
    assert [(row.index, row.title, row.source) for row in rows] == [(0, "Frisch", "ndr"),
                                                                    (1, "Alt", "ts")]
    assert rows[0].date == iso(FRESH)
    assert rows[0].link == ENTRIES[0]["link"]
    assert not hasattr(rows[0], "content")


def test_list_hours_and_only_filters():
    fresh, = mcp_server.list_articles(hours=24)
    assert fresh.title == "Frisch"
    ndr = mcp_server.list_articles(only=["ndr"])
    assert [row.title for row in ndr] == ["Frisch"]


def test_list_unknown_feed_id_is_a_tool_error():
    with pytest.raises(ToolError):
        mcp_server.list_articles(only=["nope"])


def test_get_returns_the_markdown_body():
    article, = mcp_server.get([1])
    assert article.title == "Alt"
    assert article.content == "# Alt\n\nText."
    assert article.date == iso(OLD)


def test_get_rejects_indexes_outside_the_index():
    with pytest.raises(ToolError) as error:
        mcp_server.get([0, 7])
    assert "the index holds 2 articles" in str(error.value)


def test_get_reports_a_missing_article_file(tree):
    (tree / "ts" / "bbb2.md").unlink()
    with pytest.raises(ToolError) as error:
        mcp_server.get([1])
    assert "not readable" in str(error.value)


def test_orphans_lists_files_the_index_does_not_know():
    assert [path.replace("\\", "/") for path in mcp_server.orphans()] == ["ndr/ghost.md"]


def test_feeds_info_answers_with_the_config():
    feeds = mcp_server.feeds_info()
    assert [(feed.id, feed.name, feed.language) for feed in feeds] == [
        ("ndr", "NDR", "de"), ("ts", "Tagesschau", "de")]
    assert feeds[0].categories == ["local"]


# ------------------------------------------------- rejected calls, both paths

def test_remove_without_a_mode_is_a_tool_error():
    with pytest.raises(ToolError):
        mcp_server._run_command("remove", verbose=False, hours=None,
                                all=False, orphans=False)


@pytest.mark.anyio
async def test_scrape_without_filter_answers_instead_of_hanging():
    """Regression: SystemExit across anyio's thread bridge lost the call.

    Without the worker-side conversion this test times out instead of
    raising, because the awaited run never returns.
    """
    with anyio.fail_after(10):
        with pytest.raises(ToolError):
            await mcp_server.scrape(_NoProgress())


# ------------------------------------------------------- the mcp CLI's loader

def test_mcp_cli_loads_the_file_without_a_sys_modules_entry():
    """Regression: mcp dev/run exec_module WITHOUT registering sys.modules.

    A future import of annotations in mcp_server.py turns dataclass field
    annotations into strings, which dataclasses then resolves through
    sys.modules - and the CLI's loader crashes. Loading under a name that
    is not in sys.modules reproduces the CLI path exactly.
    """
    name = "mcp_server_cli_style_load"
    assert name not in sys.modules
    spec = importlib.util.spec_from_file_location(name, Path(mcp_server.__file__))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.mcp.name == "news-scraper"


# ------------------------------------------------------------------- serving

class TestServe:
    """Which transport serve chooses, and how it configures the HTTP one."""

    @pytest.fixture
    def runs(self, monkeypatch) -> list:
        calls: list = []
        monkeypatch.setattr(mcp_server.mcp, "run",
                            lambda *args, **kwargs: calls.append((args, kwargs)))
        return calls

    def test_without_an_address_the_server_runs_on_stdio(self, runs):
        mcp_server.serve()
        assert runs == [((), {})]

    def test_an_address_serves_streamable_http_there(self, runs):
        mcp_server.serve(host="0.0.0.0", port=8000)
        args, kwargs = runs[0]
        assert args == ()
        assert kwargs["transport"] == "streamable-http"
        assert kwargs["host"] == "0.0.0.0"
        assert kwargs["port"] == 8000

    def test_the_dns_rebinding_guard_stays_off(self, runs):
        # A hosted server is reached by domain or IP; the guard would 421 it.
        mcp_server.serve(host="0.0.0.0", port=8000)
        assert runs[0][1]["transport_security"].enable_dns_rebinding_protection is False

    def test_a_lone_host_falls_back_to_the_default_port(self, runs):
        mcp_server.serve(host="0.0.0.0")
        assert runs[0][1]["port"] == 8000

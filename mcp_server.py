"""MCP server: the commands of main.py as tools an AI can call.

Two paths run through this file. The read tools (list, get, orphans,
feeds_info) answer with structured data straight from index.json and the
article files - a host and a model parse JSON better than a log table.
The commands that change the world (scrape, remove) build the argv list of
their command and run it through the same pipeline as the CLI - argparse
parses argv and nothing else does - and answer with the command's own log
lines.

scrape takes minutes on big feeds, and hosts enforce their own tool-call
timeouts. The SDK's report_progress is a no-op unless the caller asked for
progress, so the scrape tool also runs a five-second heartbeat while the
pipeline works in a thread: spec-compliant hosts reset their timeout clock
on each tick, silent hosts notice nothing.

Failure is always a raised ``ToolError``: exit codes say only ran or not,
and the SDK turns any other exception into a generic crash that swallows
the explanation. A call argparse rejects would end the process through
``SystemExit`` - fatal for a server that must outlive one bad call - so
that is caught and raised as a ``ToolError`` too.

Run (the ``mcp`` command of the CLI, see ``main.py``):
    uv run python main.py mcp                              # stdio: a host launches this
    uv run python main.py mcp --host 0.0.0.0 --port 8000   # HTTP at :8000/mcp
    uv run mcp dev mcp_server.py                           # poke it in the Inspector (needs npx)

Do NOT add ``from __future__ import annotations`` back to this module: the
``mcp`` CLI (dev/run) loads the file outside the import machinery, with
exec_module but no sys.modules entry, and dataclasses resolve string
annotations through sys.modules - importing the file then dies with
``AttributeError: 'NoneType' object has no attribute '__dict__'``. The
annotations here are evaluated eagerly and need no strings.
"""

import io
import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.server.transport_security import TransportSecuritySettings
from mcp_types import ToolAnnotations

from main import CONFIG_PATH, EXIT_FAILURE, EXPORT_DIR, Application
from src.cli import MCP_DEFAULT_PORT, REMOVE, SCRAPE, Selection
from src.fetcher import Fetcher
from src.index import ArticleIndex, IndexEntry, IndexFormatError
from src.logger import Logger
from src.rss_reader import ConfigError, RssReader, UnknownIdError

REPO_ROOT = Path(__file__).resolve().parent

mcp = MCPServer(
    "news-scraper",
    instructions="Scrapes the RSS feeds from config.json and saves each article as a "
                 "markdown file. scrape fetches the feeds, list shows what is saved, "
                 "get returns saved articles with their full text, remove deletes "
                 "them. list and get answer as structured data (title, link, date, "
                 "plus source and index); scrape and remove answer as log lines. The "
                 "index in a list row is the argument get and remove work with.",
)


# --------------------------------------------------------------- the JSON shapes


@dataclass(frozen=True)
class Article:
    """One saved article as the manifest knows it - no body text."""

    title: str
    link: str
    date: str  # ISO-8601 UTC, as index.json stores it
    source: str
    index: int  # position in the manifest: the id get and remove take


@dataclass(frozen=True)
class FullArticle(Article):
    """One saved article including its markdown body."""

    content: str


@dataclass(frozen=True)
class Feed:
    """One configured feed: the vocabulary the filters accept."""

    id: str
    name: str
    language: str
    categories: list[str]


# ------------------------------------------------------------------- plumbing
#
# Every reader here works on the same files and rules the CLI uses, with a
# Logger whose stream goes nowhere: these tools answer with data, not log
# text, but anomalies must stay visible in the server's log, never on
# stdout (the protocol wire under stdio).

def _quiet_logger() -> Logger:
    return Logger(stream=io.StringIO())


_reader = RssReader(Fetcher(logger=_quiet_logger()), _quiet_logger())


def _load_index() -> ArticleIndex:
    index = ArticleIndex(EXPORT_DIR, _quiet_logger())
    try:
        index.load()
    except IndexFormatError as error:
        raise ToolError(str(error)) from error
    return index


def _slugs_for_ids(ids: list[str]) -> set[str]:
    """Feed ids are config's closed vocabulary: unknown ids abort, as in the CLI."""
    try:
        sources = _reader.select(_reader.read_config(CONFIG_PATH), Selection(ids=tuple(ids)))
    except ConfigError as error:
        raise ToolError(str(error)) from error
    except UnknownIdError as error:
        raise ToolError(str(error)) from error
    return {source.slug for source in sources}


def _row(index: int, entry: IndexEntry) -> dict:
    return {"title": entry.title, "link": entry.link, "date": entry.published_utc_iso,
            "source": entry.source, "index": index}


def _argv(command: str, *, verbose: bool, **options: object) -> list[str]:
    """Turn typed tool arguments into the argv list ``Application.run`` parses.

    Flags whose value is a list carry space separated values in one string,
    exactly like ``python main.py scrape -o "ts ndr"``. A tool call with no
    filter at all produces no flag and argparse - not this function - calls
    it invalid.
    """
    argv = ["-v"] if verbose else []
    argv.append(command)
    for flag, value in options.items():
        if value is None or value is False:
            continue
        if value is True:
            argv.append(f"--{flag}")
        elif isinstance(value, list):
            values = [str(item) for item in value]
            argv += values if flag == "indexes" else [f"--{flag}", " ".join(values)]
        else:
            argv += [f"--{flag}", str(value)]
    return argv


def _outcome(argv: list[str], code: int, capture) -> str:
    """One run's verdict: its log lines, or a ToolError carrying them."""
    called = " ".join(argv)
    output = capture.getvalue().rstrip()
    if code != EXIT_FAILURE:
        return output or "command finished without output"
    raise ToolError(f"{called}\n{output}" if output else called)


def _run_command(command: str, **options: object) -> str:
    """Run one command the way the CLI would and answer with its own output."""
    capture = io.StringIO()
    application = Application(logger=Logger(stream=capture))
    argv = _argv(command, **options)
    try:
        code = application.run(argv)
    except SystemExit:  # argparse rejected the call and tried to end the program
        raise ToolError(f"{' '.join(argv)} - rejected by the argument parser; "
                        "see the tool's description") from None
    except Exception as error:  # the server must outlive any single bad call
        raise ToolError(f"{' '.join(argv)} - {type(error).__name__}: {error}\n"
                        f"{capture.getvalue().rstrip()}") from error
    return _outcome(argv, code, capture)


class _CapturingStream:
    """A Logger stream that buffers everything and remembers the last line.

    The buffer becomes the tool result at the end of the run; the last line
    rides along in the scrape progress heartbeat, so a waiting host sees the
    run move instead of a bare spinner.
    """

    def __init__(self) -> None:
        self._buffer = io.StringIO()
        self.last_line = ""

    def write(self, text: str) -> int:
        self._buffer.write(text)
        for line in text.splitlines():
            if line:
                self.last_line = line
        return len(text)

    def getvalue(self) -> str:
        return self._buffer.getvalue()


# --------------------------------------------------------------------- tools

READ_ONLY = ToolAnnotations(read_only_hint=True)
SCRAPER = ToolAnnotations(title="scrape feeds", open_world_hint=True, idempotent_hint=True)


class _RejectedByArgparse(Exception):
    """Argparse rejected the argv and tried to end the process.

    ``SystemExit`` is a ``BaseException``: it must not cross the anyio thread
    bridge from the pipeline worker, which loses it and leaves the tool call
    hanging forever. The worker raises this instead.
    """


@mcp.tool(annotations=SCRAPER)
async def scrape(
    ctx: Context,
    all_feeds: bool = False,
    only: list[str] | None = None,
    language: list[str] | None = None,
    category: list[str] | None = None,
    verbose: bool = False,
) -> str:
    """Download the selected feeds and save every new article as markdown.

    At least one of all_feeds, only, language or category is required; the
    filters combine with AND and the values inside one filter with OR. Feed
    ids come from feeds_info. Articles already saved are not fetched again,
    so repeating a call is cheap. A big scrape takes minutes: its progress
    is reported while it runs. Prefer one feed per call (only=["ts"]) if
    your host's tool timeout is short. The result is the run's log lines.
    """
    capture = _CapturingStream()
    application = Application(logger=Logger(stream=capture))
    argv = _argv(SCRAPE, all=all_feeds, only=only, language=language,
                 category=category, verbose=verbose)
    started = time.monotonic()

    async def heartbeat() -> None:
        while True:
            await anyio.sleep(5)
            try:
                await ctx.report_progress(round(time.monotonic() - started, 1),
                                          message=capture.last_line)
            except Exception:  # a host that stopped listening must not kill the run
                return

    code = EXIT_FAILURE

    def run_pipeline() -> int:
        try:
            return application.run(argv)
        except SystemExit as rejected:
            raise _RejectedByArgparse from rejected

    try:
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(heartbeat)
            code = await anyio.to_thread.run_sync(run_pipeline)
            tasks.cancel_scope.cancel()
    except _RejectedByArgparse:  # argparse rejected the call and tried to end the program
        raise ToolError(f"{' '.join(argv)} - rejected by the argument parser; "
                        "see the tool's description") from None
    except Exception as error:  # the server must outlive any single bad call
        raise ToolError(f"{' '.join(argv)} - {type(error).__name__}: {error}\n"
                        f"{capture.getvalue().rstrip()}") from error
    return _outcome(argv, code, capture)


@mcp.tool(name="list", annotations=READ_ONLY)
def list_articles(hours: int | None = None, only: list[str] | None = None) -> list[Article]:
    """List the saved articles as structured rows: title, link, date (ISO-8601
    UTC), source feed id and index.

    Optionally restrict to articles younger than `hours` hours or to the
    feeds listed in `only` (ids from feeds_info). The article body is not
    included - get returns it. The shown index is what get and remove take.
    """
    rows = list(enumerate(_load_index().entries))
    if only:
        slugs = _slugs_for_ids(only)
        rows = [(index, entry) for index, entry in rows if entry.source in slugs]
    if hours is not None:
        cutoff = datetime.now(UTC) - timedelta(hours=hours)
        rows = [(index, entry) for index, entry in rows if entry.published >= cutoff]
    return [Article(**_row(index, entry)) for index, entry in rows]


@mcp.tool(annotations=READ_ONLY)
def get(indexes: list[int]) -> list[FullArticle]:
    """Return whole saved articles - title, link, date, source, index and the
    full markdown content - by their index as list shows it.
    """
    index = _load_index()
    entries = index.entries
    invalid = [number for number in indexes if not 0 <= number < len(entries)]
    if invalid:
        raise ToolError("no article at index " + ", ".join(map(str, invalid))
                        + f" - the index holds {len(entries)} articles")
    articles = []
    for number in indexes:
        entry = entries[number]
        path = index.path_for(entry)
        try:
            content = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as error:
            raise ToolError(f"article file not readable: {path}: {error}") from error
        articles.append(FullArticle(**_row(number, entry), content=content.rstrip("\n")))
    return articles


@mcp.tool(annotations=READ_ONLY)
def orphans() -> list[str]:
    """List every file under export/ that the index does not know (the
    manifest itself apart), as paths relative to export/. Leftovers of
    interrupted runs; remove with the remove tool's orphans mode.
    """
    index = _load_index()
    return [str(path.relative_to(index.root)) for path in index.unindexed_markdown()]


@mcp.tool(annotations=ToolAnnotations(destructive_hint=True))
def remove(hours: int | None = None, all: bool = False, orphans: bool = False,
           verbose: bool = False) -> str:
    """Delete saved articles and their index entries. Destructive.

    Exactly one of hours, all or orphans is required: hours removes articles
    published before that many hours ago, all removes every saved article,
    orphans removes files the index does not know. The result is the run's
    log lines.
    """
    return _run_command(REMOVE, hours=hours, all=all, orphans=orphans, verbose=verbose)


@mcp.tool(annotations=READ_ONLY)
def feeds_info() -> list[Feed]:
    """List the configured feeds as structured rows: id, name, language and
    categories. These are the values scrape's only/language/category and
    list's only filter accept.
    """
    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    return [Feed(id=feed["id"], name=feed["name"], language=feed["lang"],
                 categories=list(feed["category"])) for feed in config]


def serve(host: str | None = None, port: int | None = None) -> None:
    """Run the server until the process is stopped: stdio, or streamable-http.

    No address means stdio, the transport hosts use when they launch the
    program themselves. An address selects streamable-http and switches off
    the SDK's DNS-rebinding guard: it accepts only loopback ``Host`` headers,
    and a hosted server is reached by domain or IP. Access control was never
    the transport's job - the server has no auth; who may reach the port is
    whoever publishes it.
    """
    if host is None:
        mcp.run()
        return
    # The Cli fills the default when only --host is given; falling back here
    # too keeps serve() honest when it is called on its own.
    mcp.run(transport="streamable-http", host=host,
            port=MCP_DEFAULT_PORT if port is None else port,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))

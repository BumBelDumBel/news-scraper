"""Command line parsing: turn argv into what the pipeline should do.

The program dispatches on a command: ``python main.py [-v] <command> [options]``.
The global ``-v`` goes before the command and each command carries its own
options after it, so the two help pages differ: ``python main.py -h`` lists the
commands, ``python main.py scrape -h`` explains the selectors.

argparse reads argv - the command lookup, the help pages and the stop on a bad
call are all its own. This module only says which options exist and what a
parsed command means for the pipeline: a ``Selection`` for scrape, ``ListArgs``,
``RemoveArgs`` or ``GetArgs`` for the storage commands and ``McpArgs`` for the
MCP server. Matching feed ids
against the configured feeds is the rss_reader's job, which is why an unknown
``-o`` id is reported there and not here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field

SCRAPE = "scrape"
LIST = "list"
REMOVE = "remove"
GET = "get"
MCP = "mcp"

#: what ``mcp`` falls back to when only one of --host/--port is given
MCP_DEFAULT_HOST = "127.0.0.1"
MCP_DEFAULT_PORT = 8000

_SELECTORS = ("-a/--all", "-o/--only", "-l/--language", "-c/--category")


@dataclass(frozen=True)
class Selection:
    """What the user asked for. Filters are combined with AND, values OR'd."""

    all_feeds: bool = False
    ids: tuple[str, ...] = field(default=())
    languages: tuple[str, ...] = field(default=())
    categories: tuple[str, ...] = field(default=())

    def is_empty(self) -> bool:
        return not (self.all_feeds or self.ids or self.languages or self.categories)

    def describe(self) -> str:
        parts = []
        if self.all_feeds:
            parts.append("all feeds")
        if self.ids:
            parts.append("ids=" + " ".join(self.ids))
        if self.languages:
            parts.append("language=" + " ".join(self.languages))
        if self.categories:
            parts.append("category=" + " ".join(self.categories))
        return ", ".join(parts) if parts else "no filter"


@dataclass(frozen=True)
class ListArgs:
    """What to show: young ones, one feed's, the orphans, or everything."""

    hours: int | None = None
    ids: tuple[str, ...] = ()
    short: bool = False
    orphans: bool = False


@dataclass(frozen=True)
class RemoveArgs:
    """What to delete: one of -t, --all, --orphans - argparse enforces exactly one."""

    hours: int | None = None
    everything: bool = False
    orphans: bool = False


@dataclass(frozen=True)
class GetArgs:
    """Which articles to print, by their position in the index list."""

    indexes: tuple[int, ...] = ()


@dataclass(frozen=True)
class McpArgs:
    """How to serve the MCP tools: stdio, or streamable-http at an address.

    Both unset means stdio. ``Cli`` fills in the missing default when only one
    flag is given, so a set ``McpArgs`` always carries a complete address.
    """

    host: str | None = None
    port: int | None = None


@dataclass(frozen=True)
class Invocation:
    """One program call: which command, what it acts on, how loud it is.

    ``verbose`` deliberately stays out of the per-command arguments: the log
    level applies to the whole application, the arguments only to one command.
    """

    command: str
    args: Selection | ListArgs | RemoveArgs | GetArgs | McpArgs
    verbose: bool = False


def _split_values(raw: str) -> tuple[str, ...]:
    return tuple(value.lower() for value in raw.split() if value)


def _index_value(raw: str) -> int:
    """argparse type for get's INDEX: a position, so a whole number from 0 up.

    A negative number would index Python lists from the end - 'get -1' would
    print the last article - which is not a position in index.json. Rejecting
    it here keeps that interpretation out of the pipeline.
    """
    try:
        value = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"{raw!r} is not a whole number") from None
    if value < 0:
        raise argparse.ArgumentTypeError(f"{raw!r} is negative - indexes count up from 0")
    return value


class Cli:
    """Builds the parser and turns argv into an ``Invocation``."""

    _SCRAPE_EPILOG = """\
examples:
  python main.py scrape -a                    all feeds in config.json
  python main.py scrape -o "ts ndr"           only Tagesschau and NDR
  python main.py scrape -l de -c tech         German AND tech -> ComputerBase only
  python main.py scrape -c "politics local"   politics OR local feeds

-a, -o, -l and -c are combined with AND; the space separated values inside one
flag are OR'd. -a selects all feeds and is therefore the neutral element:
'-a -l de' behaves exactly like '-l de'. A repeated flag replaces the previous
one, so put all values of a filter into a single quoted string.
"""

    _LIST_EPILOG = """\
examples:
  python main.py list                 every saved article
  python main.py list -s              index and title only
  python main.py list -t 8            only those younger than eight hours
  python main.py list -t 12 -o "ts"   last twelve hours from Tagesschau only
  python main.py list --orphans       files under export/ missing from the index

The table reads '<index> <pubDate> <source> <title>' (with -s: '<index>
<title>'); the index is the article's position in export/index.json. -o takes
the feed ids from config.json. --orphans cannot be combined with -s, -t or -o.
"""

    _REMOVE_EPILOG = """\
examples:
  python main.py remove -t 24         every article older than 24 hours
  python main.py remove --all         the whole export
  python main.py remove --orphans     files that index.json does not know

-t, --all and --orphans are exclusive and one of them is required. An article
file and its index entry are always removed together.
"""

    _GET_EPILOG = """\
examples:
  python main.py get 0                the first article
  python main.py get 3 7              two articles, split by a dashed line

The numbers are positions in export/index.json, as 'list' shows them.
"""

    _MCP_EPILOG = """\
examples:
  python main.py mcp                              stdio: a desktop host launches this
  python main.py mcp --host 0.0.0.0 --port 8000   HTTP MCP at :8000/mcp

Without --host/--port the server speaks MCP over stdin/stdout, the way hosts
that launch it as a subprocess expect; the tool answers are the only thing
on stdout. --host or --port switches to streamable-http, the missing flag
falling back to 127.0.0.1 and 8000.
"""

    def __init__(self) -> None:
        self._parser = argparse.ArgumentParser(
            prog="python main.py",
            description="Scrape the RSS feeds from config.json, save every article "
                        "as a uuid-named markdown file under export/<feed>/ and keep "
                        "the manifest in export/index.json.",
            epilog="Every command has its own options; run "
                   "'python main.py <command> -h' to see them.",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._parser.add_argument("-v", "--verbose", action="store_true",
                                  help="also log the per-article detail")

        subparsers = self._parser.add_subparsers(dest="command", metavar="command", required=True)
        # A new command adds its subparser here and one entry in _builders below.
        self._scrape_parser = subparsers.add_parser(
            SCRAPE,
            help="download the selected feeds and save their articles",
            description="Download the feeds selected from config.json and save every "
                        "article as a markdown file under export/<feed>/.",
            epilog=self._SCRAPE_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._scrape_parser.add_argument("-a", "--all", action="store_true",
                                         help="scrape every feed listed in config.json")
        self._scrape_parser.add_argument("-o", "--only", metavar='"id id ..."',
                                         help="only these feed ids from config.json")
        self._scrape_parser.add_argument("-l", "--language", metavar='"lang ..."',
                                         help="only feeds in these languages")
        self._scrape_parser.add_argument("-c", "--category", metavar='"category ..."',
                                         help="only feeds carrying one of these categories")

        self._list_parser = subparsers.add_parser(
            LIST,
            help="list the saved articles as a table",
            description="Show the articles recorded in export/index.json.",
            epilog=self._LIST_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._list_parser.add_argument("-t", "--hours", type=int, metavar="HOURS",
                                       help="only articles published in the last HOURS hours")
        self._list_parser.add_argument("-o", "--only", metavar='"id id ..."',
                                       help="only articles from feeds with these ids")
        self._list_parser.add_argument("-s", "--short", action="store_true",
                                       help="print only '<index> <title>'")
        self._list_parser.add_argument("--orphans", action="store_true",
                                       help="list files under export/ that the index "
                                            "does not know instead")

        self._remove_parser = subparsers.add_parser(
            REMOVE,
            help="delete saved articles and their index entries",
            description="Delete article files together with their entries in "
                        "export/index.json.",
            epilog=self._REMOVE_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        delete_whom = self._remove_parser.add_mutually_exclusive_group(required=True)
        delete_whom.add_argument("-t", "--hours", type=int, metavar="HOURS",
                                 help="remove articles published before HOURS hours ago")
        delete_whom.add_argument("-a", "--all", action="store_true",
                                 help="remove every saved article")
        delete_whom.add_argument("--orphans", action="store_true",
                                 help="remove files that the index does not know")

        self._get_parser = subparsers.add_parser(
            GET,
            help="print article files to the console",
            description="Print the markdown of the given articles, in index order.",
            epilog=self._GET_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._get_parser.add_argument("index", nargs="+", type=_index_value, metavar="INDEX",
                                      help="which articles to print, by their index")

        self._mcp_parser = subparsers.add_parser(
            MCP,
            help="serve the MCP tools to an AI host",
            description="Serve the scraper's tools over MCP: stdio, or streamable-http "
                        "when --host/--port give an address.",
            epilog=self._MCP_EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._mcp_parser.add_argument("--host", metavar="HOST",
                                      help="serve streamable-http on this address")
        self._mcp_parser.add_argument("--port", type=int, metavar="PORT",
                                      help="serve streamable-http on this port")

        #: command -> how its parsed namespace becomes the pipeline's input
        self._builders: dict[
            str, Callable[..., Selection | ListArgs | RemoveArgs | GetArgs | McpArgs]
        ] = {
            SCRAPE: self._scrape_selection,
            LIST: self._list_args,
            REMOVE: self._remove_args,
            GET: self._get_args,
            MCP: self._mcp_args,
        }

    @property
    def commands(self) -> tuple[str, ...]:
        return tuple(self._builders)

    def parse(self, argv: list[str]) -> Invocation:
        """Parse argv into the command, its arguments and the log level.

        A call argparse rejects - no command, an unknown command, an option that
        does not belong to the command, a positional left out - ends the program
        through argparse itself.
        """
        args = self._parser.parse_args(argv)
        return Invocation(
            command=args.command,
            args=self._builders[args.command](args),
            verbose=args.verbose,
        )

    def _scrape_selection(self, args: argparse.Namespace) -> Selection:
        if not (args.all or args.only or args.language or args.category):
            self._scrape_parser.error(
                "no feed filter given - one of " + ", ".join(_SELECTORS) + " is required")
        return Selection(
            all_feeds=args.all,
            ids=_split_values(args.only) if args.only else (),
            languages=_split_values(args.language) if args.language else (),
            categories=_split_values(args.category) if args.category else (),
        )

    def _list_args(self, args: argparse.Namespace) -> ListArgs:
        result = ListArgs(
            hours=args.hours,
            ids=_split_values(args.only) if args.only else (),
            short=args.short,
            orphans=args.orphans,
        )
        if result.orphans and (result.hours is not None or result.ids or result.short):
            self._list_parser.error(
                "--orphans cannot be combined with -s/--short, -t/--hours or -o/--only")
        return result

    def _remove_args(self, args: argparse.Namespace) -> RemoveArgs:
        # The group is required and exclusive, so exactly one option is set.
        return RemoveArgs(hours=args.hours, everything=args.all, orphans=args.orphans)

    def _get_args(self, args: argparse.Namespace) -> GetArgs:
        return GetArgs(indexes=tuple(args.index))

    def _mcp_args(self, args: argparse.Namespace) -> McpArgs:
        if args.host is None and args.port is None:
            return McpArgs()
        port = MCP_DEFAULT_PORT if args.port is None else args.port
        host = MCP_DEFAULT_HOST if args.host is None else args.host
        return McpArgs(host=host, port=port)

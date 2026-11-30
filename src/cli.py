"""Command line parsing: turn argv into what the pipeline should do.

The program dispatches on a command: ``python main.py [-v] <command> [options]``.
The global ``-v`` goes before the command and each command carries its own
options after it, so the two help pages differ: ``python main.py -h`` lists the
commands, ``python main.py scrape -h`` explains the selectors.

argparse reads argv - the command lookup, the help pages and the stop on a bad
call are all its own. This module only says which options exist and what a
parsed command means for the pipeline. Matching the feed selectors against the
configured feeds is the rss_reader's job, which is why an unknown ``-o`` id is
reported there and not here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from dataclasses import dataclass, field

_SELECTORS = ("-a/--all", "-o/--only", "-l/--language", "-c/--category")

_SCRAPE = "scrape"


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
class Invocation:
    """One program call: which command, what it acts on, how loud it is.

    ``verbose`` deliberately stays out of ``Selection``: the selection describes
    feeds, the log level applies to the whole application.
    """

    command: str
    selection: Selection
    verbose: bool = False


def _split_values(raw: str) -> tuple[str, ...]:
    return tuple(value.lower() for value in raw.split() if value)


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

    def __init__(self) -> None:
        self._parser = argparse.ArgumentParser(
            prog="python main.py",
            description="Scrape the RSS feeds from config.json and save every "
                        "article as a markdown file under export/<feed>/.",
            epilog="Every command has its own options; run "
                   "'python main.py <command> -h' to see them.",
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._parser.add_argument("-v", "--verbose", action="store_true",
                                  help="also log the per-article detail")

        subparsers = self._parser.add_subparsers(dest="command", metavar="command", required=True)
        # A new command adds its subparser here and one entry in _builders below.
        self._scrape_parser = subparsers.add_parser(
            _SCRAPE,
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

        #: command -> how its parsed namespace becomes the pipeline's input
        self._builders: dict[str, Callable[[argparse.Namespace], Selection]] = {
            _SCRAPE: self._scrape_selection,
        }

    @property
    def commands(self) -> tuple[str, ...]:
        return tuple(self._builders)

    def parse(self, argv: list[str]) -> Invocation:
        """Parse argv into the command, its filter and the log level.

        A call argparse rejects - no command, an unknown command, an option that
        does not belong to the command - ends the program through argparse itself.
        """
        args = self._parser.parse_args(argv)
        return Invocation(
            command=args.command,
            selection=self._builders[args.command](args),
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

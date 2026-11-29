"""Command line parsing: turn argv into a ``Selection`` of feeds.

The program dispatches on a command: ``python main.py <command> [options]``.
``scrape`` is the only command so far and it carries the feed selectors, so the
help page differs per command: ``python main.py -h`` lists the commands,
``python main.py scrape -h`` explains the selectors.

This module only understands the arguments themselves. Matching them against
the configured feeds is the rss_reader's job, which is why an unknown ``-o`` id
is reported there and not here.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

_SELECTOR_FLAGS = ("-a/--all", "-o/--only", "-l/--language", "-c/--category")

_SCRAPE = "scrape"
_HELP_FLAGS = ("-h", "--help")
_DEBUG_FLAGS = ("-d", "--debug")


class UsageError(Exception):
    """The command line arguments are missing or contradictory.

    ``help_text`` is carried along so the caller can show the help page right
    after the message: the user sees what went wrong and how to call the program.
    """

    def __init__(self, message: str, help_text: str = "") -> None:
        super().__init__(message)
        self.help_text = help_text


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
    """One program call: which command, what it should act on, how loud to be.

    ``debug`` is deliberately not part of ``Selection``: the selection describes
    feeds, while the log level applies to the whole application.
    """

    command: str
    selection: Selection
    debug: bool = False


def _split_values(raw: str) -> tuple[str, ...]:
    return tuple(value.lower() for value in raw.split() if value)


class Cli:
    """Builds the command parser and turns argv into a ``Selection``."""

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
        self._parser.add_argument("-d", "--debug", action="store_true",
                                  help="also log the per-article detail (put it before the command)")
        subparsers = self._parser.add_subparsers(dest="command", metavar="command")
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
        #: command -> how its parsed namespace becomes the pipeline's input. A new
        #: command adds a subparser here and one entry to this table.
        self._parsers: dict[str, argparse.ArgumentParser] = {_SCRAPE: self._scrape_parser}
        self._builders: dict[str, Callable[[argparse.Namespace], Selection]] = {
            _SCRAPE: self._scrape_selection,
        }

    @property
    def commands(self) -> tuple[str, ...]:
        return tuple(self._builders)

    def help_text(self) -> str:
        """The top level help page: which commands exist."""
        return self._parser.format_help()

    def command_help_text(self, command: str) -> str:
        """The help page of one command, used when its own arguments are wrong."""
        return self._parsers[command].format_help()

    def parse(self, argv: list[str]) -> Invocation:
        """Parse argv: global options, then a command, then that command's options.

        The command is picked out by hand instead of through argparse's own
        subcommand handling, because that handling exits with code 2 and would
        hide the top level help. A missing or unknown command therefore raises a
        UsageError with the command list (exit code 1), while a bad option
        *inside* a command stays an argparse error (exit code 2) - the
        distinction between "you called the program wrong" and "you handed a
        command an option it does not have".
        """
        if not argv:
            raise UsageError(self._command_required_message(), help_text=self.help_text())

        debug = False
        position = 0
        while position < len(argv) and argv[position] in _DEBUG_FLAGS:
            debug = True
            position += 1
        command = argv[position] if position < len(argv) else ""
        rest = argv[position + 1:]

        if command in _HELP_FLAGS:
            self._parser.print_help()
            raise SystemExit(0)
        if command not in self._builders:
            raise UsageError(self._command_required_message(argv[position:]), help_text=self.help_text())
        if stray := [token for token in rest if token in _DEBUG_FLAGS]:
            raise UsageError(
                f"{stray[0]} is a global option - it goes before the command: "
                f"python main.py -d {command} ...", help_text=self.help_text())
        return Invocation(
            command=command,
            selection=self._builders[command](self._parsers[command].parse_args(rest)),
            debug=debug,
        )

    def _scrape_selection(self, args: argparse.Namespace) -> Selection:
        if not (args.all or args.only or args.language or args.category):
            raise UsageError(
                "no feed filter given - one of "
                + ", ".join(_SELECTOR_FLAGS) + " is required",
                help_text=self.command_help_text(_SCRAPE),
            )
        return Selection(
            all_feeds=args.all,
            ids=_split_values(args.only) if args.only else (),
            languages=_split_values(args.language) if args.language else (),
            categories=_split_values(args.category) if args.category else (),
        )

    def _command_required_message(self, argv: Sequence[str] = ()) -> str:
        expected = "expected one of: " + ", ".join(self.commands)
        words = [token for token in argv if not token.startswith("-")]
        if words:
            return f"unknown command '{words[0]}' - {expected}"
        selectors = [token for token in argv
                     if token.lstrip("-") in ("a", "all", "o", "only", "l", "language", "c", "category")]
        if selectors:
            # The old call form: the selectors used to sit on the program itself.
            return ("the feed selectors belong to a command now - try "
                    + " ".join(["python main.py", _SCRAPE, *argv]))
        return f"no command given - {expected}"

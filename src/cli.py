"""Command line parsing: turn argv into a ``Selection`` of feeds.

This module only understands the arguments themselves. Matching them against
the configured feeds is the rss_reader's job, which is why an unknown ``-o`` id
is reported there and not here.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field

_SELECTOR_FLAGS = ("-a/--all", "-o/--only", "-l/--language", "-c/--category")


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


def _split_values(raw: str) -> tuple[str, ...]:
    return tuple(value.lower() for value in raw.split() if value)


class Cli:
    """Builds the argument parser and produces a ``Selection``."""

    _EPILOG = """\
examples:
  python main.py -a                     all feeds in config.json
  python main.py -o "ts ndr"            only Tagesschau and NDR
  python main.py -l de -c tech          German AND tech -> ComputerBase only
  python main.py -c "politics local"    politics OR local feeds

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
            epilog=self._EPILOG,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        self._parser.add_argument("-a", "--all", action="store_true",
                                  help="scrape every feed listed in config.json")
        self._parser.add_argument("-o", "--only", metavar='"id id ..."',
                                  help="only these feed ids from config.json")
        self._parser.add_argument("-l", "--language", metavar='"lang ..."',
                                  help="only feeds in these languages")
        self._parser.add_argument("-c", "--category", metavar='"category ..."',
                                  help="only feeds carrying one of these categories")

    def help_text(self) -> str:
        return self._parser.format_help()

    def parse(self, argv: list[str]) -> Selection:
        """Parse argv. ``--help`` exits through argparse; anything invalid raises.

        With no arguments at all a UsageError carrying the help page is raised,
        so the caller can print the info plus the help page and stop.
        """
        if not argv:
            raise UsageError(
                "no command line arguments given - one of "
                + ", ".join(_SELECTOR_FLAGS) + " is required",
                help_text=self.help_text(),
            )
        args = self._parser.parse_args(argv)
        if not (args.all or args.only or args.language or args.category):
            raise UsageError(
                "no feed filter given - one of "
                + ", ".join(_SELECTOR_FLAGS) + " is required",
                help_text=self.help_text(),
            )
        return Selection(
            all_feeds=args.all,
            ids=_split_values(args.only) if args.only else (),
            languages=_split_values(args.language) if args.language else (),
            categories=_split_values(args.category) if args.category else (),
        )

"""Command line parsing: commands, the global flag, filters and the bad calls.

A bad call is argparse's own business, so those tests only assert that the
program stops (``SystemExit``, non-zero code) and that what it prints names the
problem. The option handling itself is not re-implemented here.
"""

import re

import pytest

from src.cli import Cli, Selection


@pytest.fixture
def cli() -> Cli:
    return Cli()


class TestSelections:
    def test_all_flag(self, cli):
        assert cli.parse(["scrape", "-a"]).selection == Selection(all_feeds=True)
        assert cli.parse(["scrape", "--all"]).selection == Selection(all_feeds=True)

    def test_only_splits_ids_and_lowercases(self, cli):
        assert cli.parse(["scrape", "-o", "cb TS"]).selection.ids == ("cb", "ts")

    def test_language_and_category(self, cli):
        selection = cli.parse(["scrape", "-l", "de en", "-c", "tech"]).selection
        assert selection.languages == ("de", "en")
        assert selection.categories == ("tech",)

    def test_filters_are_kept_separately_for_the_and_combination(self, cli):
        selection = cli.parse(["scrape", "-l", "de", "-c", "tech"]).selection
        assert selection.languages == ("de",)
        assert selection.categories == ("tech",)
        assert not selection.all_feeds

    def test_all_is_neutral_next_to_a_filter(self, cli):
        assert cli.parse(["scrape", "-a", "-l", "de"]).selection == Selection(all_feeds=True,
                                                                              languages=("de",))

    def test_repeated_flag_overrides_the_previous_one(self, cli):
        assert cli.parse(["scrape", "-l", "de", "-l", "en"]).selection.languages == ("en",)

    def test_extra_whitespace_is_ignored(self, cli):
        assert cli.parse(["scrape", "-o", "  ts   ndr  "]).selection.ids == ("ts", "ndr")

    def test_selection_describe_is_readable(self):
        assert Selection(categories=("tech",)).describe() == "category=tech"
        assert Selection(all_feeds=True).describe() == "all feeds"
        assert Selection().describe() == "no filter"


class TestCommands:
    def test_scrape_is_the_only_command_so_far(self, cli):
        assert cli.commands == ("scrape",)

    def test_the_command_is_part_of_the_result(self, cli):
        assert cli.parse(["scrape", "-a"]).command == "scrape"

    def test_verbose_is_off_unless_asked_for(self, cli):
        assert cli.parse(["scrape", "-a"]).verbose is False

    @pytest.mark.parametrize("flag", ["-v", "--verbose"])
    def test_the_global_flag_switches_verbose_on(self, cli, flag):
        invocation = cli.parse([flag, "scrape", "-a"])
        assert invocation.verbose is True
        assert invocation.command == "scrape"


class TestHelpPages:
    @pytest.mark.parametrize("argv", [["-h"], ["scrape", "-h"], ["scrape", "--help"], ["-v", "-h"]])
    def test_help_works_at_both_levels(self, cli, argv):
        with pytest.raises(SystemExit) as caught:
            cli.parse(argv)
        assert caught.value.code == 0

    def test_the_top_level_help_lists_the_commands_and_the_global_flag(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["-h"])
        out = capsys.readouterr().out
        # argparse lays the columns out itself, so match the words, not the spacing.
        assert "command" in out
        assert re.search(r"scrape\s+download the selected feeds", out)
        assert "-v, --verbose" in out
        assert "-a, --all" not in out

    def test_the_command_help_lists_its_selectors(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["scrape", "-h"])
        out = capsys.readouterr().out
        assert re.search(r"-a,\s+--all", out)
        assert "python main.py scrape -a" in out


class TestBadCalls:
    """Every call that cannot be acted on stops the program."""

    @pytest.mark.parametrize("argv", [
        [],                      # no command
        ["-a"],                  # a selector where a command belongs
        ["-v"],                  # a global flag with no command
        ["summarise", "-a"],     # unknown command
        ["scrape"],              # command without a filter
        ["scrape", "-x"],        # option the command does not have
        ["scrape", "-v", "-a"],  # global option in the wrong place
        ["scrape", "-o", ""],    # filter flag with an empty value
    ])
    def test_the_program_stops_with_a_non_zero_code(self, cli, argv):
        with pytest.raises(SystemExit) as caught:
            cli.parse(argv)
        assert caught.value.code != 0

    def test_an_unknown_command_is_named_in_the_message(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["summarise", "-a"])
        assert "summarise" in capsys.readouterr().err

    def test_a_missing_filter_is_explained_with_the_command_options(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["scrape"])
        error = capsys.readouterr().err
        assert "no feed filter given" in error
        assert "[-a]" in error

"""Command line parsing: commands, filters, AND semantics and the rejection cases."""

import pytest

from src.cli import Cli, Selection, UsageError


@pytest.fixture
def cli() -> Cli:
    return Cli()


class TestSelections:
    def test_all_flag(self, cli):
        assert cli.parse(["scrape", "-a"]) == Selection(all_feeds=True)
        assert cli.parse(["scrape", "--all"]) == Selection(all_feeds=True)

    def test_only_splits_ids_and_lowercases(self, cli):
        assert cli.parse(["scrape", "-o", "cb TS"]).ids == ("cb", "ts")

    def test_language_and_category(self, cli):
        selection = cli.parse(["scrape", "-l", "de en", "-c", "tech"])
        assert selection.languages == ("de", "en")
        assert selection.categories == ("tech",)

    def test_filters_are_kept_separately_for_the_and_combination(self, cli):
        selection = cli.parse(["scrape", "-l", "de", "-c", "tech"])
        assert selection.languages == ("de",)
        assert selection.categories == ("tech",)
        assert not selection.all_feeds

    def test_all_is_neutral_next_to_a_filter(self, cli):
        assert cli.parse(["scrape", "-a", "-l", "de"]) == Selection(all_feeds=True, languages=("de",))

    def test_repeated_flag_overrides_the_previous_one(self, cli):
        assert cli.parse(["scrape", "-l", "de", "-l", "en"]).languages == ("en",)

    def test_extra_whitespace_is_ignored(self, cli):
        assert cli.parse(["scrape", "-o", "  ts   ndr  "]).ids == ("ts", "ndr")


class TestCommands:
    def test_scrape_is_the_only_command_so_far(self, cli):
        assert cli.commands == ("scrape",)

    def test_no_arguments_asks_for_a_command_and_shows_the_command_help(self, cli):
        with pytest.raises(UsageError) as caught:
            cli.parse([])
        assert "no command given" in str(caught.value)
        assert "usage: python main.py" in caught.value.help_text
        assert "scrape" in caught.value.help_text
        assert "-a, --all" not in caught.value.help_text

    def test_a_bare_command_asks_for_a_filter_with_the_command_help(self, cli):
        with pytest.raises(UsageError) as caught:
            cli.parse(["scrape"])
        assert "no feed filter given" in str(caught.value)
        assert "usage: python main.py scrape" in caught.value.help_text
        assert "-a, --all" in caught.value.help_text

    def test_the_old_call_form_is_rejected_with_the_new_one(self, cli):
        with pytest.raises(UsageError) as caught:
            cli.parse(["-a"])
        assert "python main.py scrape -a" in str(caught.value)
        assert "usage: python main.py" in caught.value.help_text

    def test_an_unknown_command_is_rejected_by_name(self, cli):
        with pytest.raises(UsageError) as caught:
            cli.parse(["summarise", "-a"])
        assert "unknown command 'summarise'" in str(caught.value)

    def test_an_unknown_top_level_option_is_a_usage_error(self, cli):
        with pytest.raises(UsageError) as caught:
            cli.parse(["-x"])
        assert "no command given" in str(caught.value)

    def test_help_pages_differ_per_level(self, cli):
        assert "command" in cli.help_text()
        assert "python main.py scrape -a" in cli.command_help_text("scrape")


class TestRejections:
    def test_filter_flag_without_any_value_is_rejected(self, cli):
        with pytest.raises(UsageError):
            cli.parse(["scrape", "-o", ""])

    def test_unknown_option_inside_a_command_is_an_argparse_error(self, cli):
        with pytest.raises(SystemExit) as caught:
            cli.parse(["scrape", "-x"])
        assert caught.value.code == 2

    @pytest.mark.parametrize("argv", [["-h"], ["scrape", "-h"], ["scrape", "--help"]])
    def test_help_exits_cleanly_at_both_levels(self, cli, argv):
        with pytest.raises(SystemExit) as caught:
            cli.parse(argv)
        assert caught.value.code == 0

    def test_selection_describe_is_readable(self):
        assert Selection(categories=("tech",)).describe() == "category=tech"
        assert Selection(all_feeds=True).describe() == "all feeds"
        assert Selection().describe() == "no filter"

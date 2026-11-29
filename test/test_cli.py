"""Command line parsing: filters, AND semantics and the no-argument case."""

import pytest

from src.cli import Cli, Selection, UsageError


@pytest.fixture
def cli() -> Cli:
    return Cli()


class TestSelections:
    def test_all_flag(self, cli):
        assert cli.parse(["-a"]) == Selection(all_feeds=True)
        assert cli.parse(["--all"]) == Selection(all_feeds=True)

    def test_only_splits_ids_and_lowercases(self, cli):
        assert cli.parse(["-o", "cb TS"]).ids == ("cb", "ts")

    def test_language_and_category(self, cli):
        selection = cli.parse(["-l", "de en", "-c", "tech"])
        assert selection.languages == ("de", "en")
        assert selection.categories == ("tech",)

    def test_filters_are_kept_separately_for_the_and_combination(self, cli):
        selection = cli.parse(["-l", "de", "-c", "tech"])
        assert selection.languages == ("de",)
        assert selection.categories == ("tech",)
        assert not selection.all_feeds

    def test_all_is_neutral_next_to_a_filter(self, cli):
        assert cli.parse(["-a", "-l", "de"]) == Selection(all_feeds=True, languages=("de",))

    def test_repeated_flag_overrides_the_previous_one(self, cli):
        assert cli.parse(["-l", "de", "-l", "en"]).languages == ("en",)

    def test_extra_whitespace_is_ignored(self, cli):
        assert cli.parse(["-o", "  ts   ndr  "]).ids == ("ts", "ndr")


class TestRejections:
    def test_no_arguments_carries_the_help_page(self, cli):
        with pytest.raises(UsageError) as caught:
            cli.parse([])
        assert "no command line arguments" in str(caught.value)
        assert "-a, --all" in caught.value.help_text

    def test_filter_flag_without_any_value_is_rejected(self, cli):
        with pytest.raises(UsageError):
            cli.parse(["-o", ""])

    def test_unknown_option_is_an_argparse_error(self, cli):
        with pytest.raises(SystemExit) as caught:
            cli.parse(["-x"])
        assert caught.value.code == 2

    def test_help_exits_cleanly(self, cli):
        with pytest.raises(SystemExit) as caught:
            cli.parse(["-h"])
        assert caught.value.code == 0

    def test_selection_describe_is_readable(self):
        assert Selection(categories=("tech",)).describe() == "category=tech"
        assert Selection(all_feeds=True).describe() == "all feeds"
        assert Selection().describe() == "no filter"

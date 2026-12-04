"""Command line parsing: commands, the global flag, filters and the bad calls.

A bad call is argparse's own business, so those tests only assert that the
program stops (``SystemExit``, non-zero code) and that what it prints names the
problem. The option handling itself is not re-implemented here.
"""

import re

import pytest

from src.cli import (
    Cli,
    GetArgs,
    ListArgs,
    McpArgs,
    RemoveArgs,
    Selection,
)


@pytest.fixture
def cli() -> Cli:
    return Cli()


class TestSelections:
    def test_all_flag(self, cli):
        assert cli.parse(["scrape", "-a"]).args == Selection(all_feeds=True)
        assert cli.parse(["scrape", "--all"]).args == Selection(all_feeds=True)

    def test_only_splits_ids_and_lowercases(self, cli):
        assert cli.parse(["scrape", "-o", "cb TS"]).args.ids == ("cb", "ts")

    def test_language_and_category(self, cli):
        selection = cli.parse(["scrape", "-l", "de en", "-c", "tech"]).args
        assert selection.languages == ("de", "en")
        assert selection.categories == ("tech",)

    def test_filters_are_kept_separately_for_the_and_combination(self, cli):
        selection = cli.parse(["scrape", "-l", "de", "-c", "tech"]).args
        assert selection.languages == ("de",)
        assert selection.categories == ("tech",)
        assert not selection.all_feeds

    def test_all_is_neutral_next_to_a_filter(self, cli):
        assert cli.parse(["scrape", "-a", "-l", "de"]).args == Selection(all_feeds=True,
                                                                         languages=("de",))

    def test_repeated_flag_overrides_the_previous_one(self, cli):
        assert cli.parse(["scrape", "-l", "de", "-l", "en"]).args.languages == ("en",)

    def test_extra_whitespace_is_ignored(self, cli):
        assert cli.parse(["scrape", "-o", "  ts   ndr  "]).args.ids == ("ts", "ndr")

    def test_selection_describe_is_readable(self):
        assert Selection(categories=("tech",)).describe() == "category=tech"
        assert Selection(all_feeds=True).describe() == "all feeds"
        assert Selection().describe() == "no filter"


class TestStorageArguments:
    def test_bare_list_asks_for_everything(self, cli):
        assert cli.parse(["list"]).args == ListArgs()

    @pytest.mark.parametrize("flag", ["-t", "--hours"])
    def test_list_hours_is_an_integer(self, cli, flag):
        assert cli.parse(["list", flag, "8"]).args == ListArgs(hours=8)

    def test_list_combines_hours_and_feed_ids(self, cli):
        assert cli.parse(["list", "-t", "12", "-o", "TS"]).args == ListArgs(hours=12, ids=("ts",))

    def test_list_orphans_is_its_own_mode(self, cli):
        assert cli.parse(["list", "--orphans"]).args == ListArgs(orphans=True)

    @pytest.mark.parametrize("flag", ["-s", "--short"])
    def test_list_short_leaves_out_time_and_source(self, cli, flag):
        assert cli.parse(["list", flag]).args == ListArgs(short=True)

    def test_short_stacks_with_the_filters(self, cli):
        assert cli.parse(["list", "-s", "-t", "4", "-o", "ts"]).args == ListArgs(
            hours=4, ids=("ts",), short=True)

    def test_remove_by_age(self, cli):
        assert cli.parse(["remove", "-t", "24"]).args == RemoveArgs(hours=24)

    @pytest.mark.parametrize("flag", ["-a", "--all"])
    def test_remove_everything(self, cli, flag):
        assert cli.parse(["remove", flag]).args == RemoveArgs(everything=True)

    def test_remove_orphans(self, cli):
        assert cli.parse(["remove", "--orphans"]).args == RemoveArgs(orphans=True)

    def test_get_keeps_the_indexes_in_order(self, cli):
        assert cli.parse(["get", "3", "0", "12"]).args == GetArgs(indexes=(3, 0, 12))


class TestMcpArguments:
    def test_bare_mcp_means_stdio(self, cli):
        assert cli.parse(["mcp"]).args == McpArgs()

    def test_host_alone_switches_to_http_with_the_default_port(self, cli):
        assert cli.parse(["mcp", "--host", "0.0.0.0"]).args == McpArgs(host="0.0.0.0", port=8000)

    def test_port_alone_switches_to_http_with_the_default_host(self, cli):
        assert cli.parse(["mcp", "--port", "9000"]).args == McpArgs(host="127.0.0.1", port=9000)

    def test_host_and_port_are_taken_as_given(self, cli):
        invocation = cli.parse(["mcp", "--host", "0.0.0.0", "--port", "8000"])
        assert invocation.args == McpArgs(host="0.0.0.0", port=8000)

    def test_port_zero_survives_the_default(self, cli):
        assert cli.parse(["mcp", "--port", "0"]).args == McpArgs(host="127.0.0.1", port=0)


class TestCommands:
    def test_the_five_commands(self, cli):
        assert cli.commands == ("scrape", "list", "remove", "get", "mcp")

    def test_the_command_is_part_of_the_result(self, cli):
        assert cli.parse(["scrape", "-a"]).command == "scrape"
        assert cli.parse(["list"]).command == "list"

    def test_verbose_is_off_unless_asked_for(self, cli):
        assert cli.parse(["scrape", "-a"]).verbose is False

    @pytest.mark.parametrize("flag", ["-v", "--verbose"])
    def test_the_global_flag_switches_verbose_on(self, cli, flag):
        invocation = cli.parse([flag, "scrape", "-a"])
        assert invocation.verbose is True
        assert invocation.command == "scrape"


class TestHelpPages:
    @pytest.mark.parametrize("argv", [
        ["-h"], ["scrape", "-h"], ["scrape", "--help"], ["-v", "-h"],
        ["list", "-h"], ["remove", "-h"], ["get", "-h"], ["mcp", "-h"],
    ])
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
        assert re.search(r"list\s+list the saved articles", out)
        assert re.search(r"remove\s+delete saved articles", out)
        assert re.search(r"get\s+print article files", out)
        assert re.search(r"mcp\s+serve the MCP tools", out)
        assert "-v, --verbose" in out
        assert "-a, --all" not in out

    def test_the_command_help_lists_its_selectors(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["scrape", "-h"])
        out = capsys.readouterr().out
        assert re.search(r"-a,\s+--all", out)
        assert "python main.py scrape -a" in out

    def test_the_list_help_shows_its_options(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["list", "-h"])
        out = capsys.readouterr().out
        assert "-t, --hours" in out
        assert "--orphans" in out
        assert 'python main.py list -t 12 -o "ts"' in out

    def test_the_mcp_help_shows_its_options(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["mcp", "-h"])
        out = capsys.readouterr().out
        assert "--host" in out
        assert "--port" in out
        assert "python main.py mcp --host 0.0.0.0 --port 8000" in out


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
        ["remove"],              # remove without -t, --all or --orphans
        ["remove", "-t", "1", "--all"],     # two removal modes at once
        ["remove", "--orphans", "-a"],      # ... also with the orphans
        ["remove", "-t", "soon"],           # hours must be a number
        ["get"],                            # get without any index
        ["get", "-o", "ts"],                # get takes numbers, not filters
        ["get", "-1"],                      # an index is a position, never negative
        ["get", "1.5"],                     # ... and a whole number
        ["list", "--orphans", "-t", "4"],    # --orphans is its own mode
        ["list", "--orphans", "-o", "ts"],   # ... against both filters
        ["list", "--orphans", "-s"],         # ... and against the short flag
        ["mcp", "--port", "loud"],          # port must be a number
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

    def test_a_remove_without_a_mode_names_its_group(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["remove"])
        error = capsys.readouterr().err
        assert "one of the arguments" in error

    def test_a_get_without_indexes_names_the_positional(self, cli, capsys):
        with pytest.raises(SystemExit):
            cli.parse(["get"])
        assert "INDEX" in capsys.readouterr().err

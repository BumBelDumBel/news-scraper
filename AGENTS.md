# AGENTS.md — news-scraper

Constraints the code does not show. What the software does and how to run it: `README.md`.
How a module works: that module's docstring.

## Toolchain and tests

- Python >= 3.12 through `uv`, never pip directly. Banned by decision: `feedparser`, `lxml`, the stdlib
  `logging`. Any new dependency needs the supervisor's approval.
- Never trust `ruff check --fix --unsafe-fixes`: one suggested simplification inverted a filter's meaning,
  so review every `SIM`/`RET` change by hand.
- Tests run offline on the committed fixtures in `test/fixtures/`; only `tools/make_fixtures.py` may reach
  the network, and the suite never runs it. Fixtures are pinned by feed-item index (`ITEMS` there), so
  refreshing can change which article one is and force new assertions.
- Live scraping is verification, not iteration: one `scrape -o <id>` run per verification, never a loop.

## Behaviour the code must keep

- Per-article chatter logs at `DEBUG` and is silent until the global `-v`; anomalies — undated item, scrape
  failure, unusable feed, rate-limit wait — stay `WARNING`/`ERROR`, so a quiet run is never a silent one.
- argparse parses argv and nothing else does, even where that costs the exact wording of an error. An exit
  code says only *ran* or *did not run*; which non-zero number it is carries no meaning.

# Rules of Repo — news-scraper

Repo-specific facts and constraints that the process rules in `rules_of_work.md`
deliberately leave open. Keep this file to what an agent cannot infer safely from the
code; user-facing explanation belongs in `README.md`.

## Toolchain and dependencies

- Python >= 3.12, managed with `uv`. Never install packages with pip directly.
- Runtime dependencies stay lean on purpose: `requests`, `beautifulsoup4`, and the stdlib
  (`xml.etree.ElementTree` for feeds, `html.parser` for pages). Dev group: `pytest`, `ruff`.
- No `feedparser`, no `lxml`, no stdlib `logging`. Any new dependency needs approval
  (rule 2j).

## Checks to run

- `uv run ruff check .` — lint gate; configuration lives in `pyproject.toml`
  (`E,F,I,UP,B,SIM,C4,RET,ARG,RUF`, line length 120; `B024` and `RUF001` are ignored with a
  reason stated there).
- `uv run pytest -o addopts=""` — `pyproject.toml` already sets `addopts = "-q"`, so an
  extra `-q` on the command line silences the summary line and the test count.
- Never apply `ruff check --fix --unsafe-fixes` blindly: one suggested simplification
  inverted a filter's meaning. Review every `SIM`/`RET` change by hand.

## Fixtures and network use

- Tests run offline. Committed fixtures under `test/fixtures/` are real feeds and pages,
  captured once by `uv run python tools/make_fixtures.py [--only <slug>] [--dest <dir>]`.
  That tool is the only code allowed to hit the network, and it is not run by the suite.
- Fixture files are pinned by feed-item index (`ITEMS` in that tool); refreshing them can
  swap which article a fixture is, which then requires new assertions.
- Live scraping is for verification, not for iteration: `python main.py scrape -o <id>` once, or a
  single URL through `src.fetcher.Fetcher`, never a loop. ComputerBase answers request
  bursts with HTTP 429; the fetcher waits out `Retry-After` (capped at 20 s) before its one
  retry. Reuters blocks us entirely (CloudFront 401) — do not add it back without a new
  network.

## Constraints the code does not show

- The target file name is computed from feed metadata before any request; an existing file
  means the article is not fetched at all. That skip is the design, not an optimisation.
- Timestamps keep the feed's own UTC offset; never convert to local or UTC time.
- A scraper is a subclass of `ArticleScraper` carrying class variables only (selectors, text
  patterns, pagination) — no per-site methods. Adding a site: config entry, one module in
  `src/scrapers/`, fixtures, a test module. The registry discovers it; no central list edits.
  (The pipeline order, the base-class design and this recipe are architecture: they move to
  `docs/` when that task runs, and stay here until it does.)
- Per-article chatter is `DEBUG`, off by default; `-d` before the command enables it
  application-wide. Anomalies — undated item, scrape failure, unusable feed, rate-limit
  wait — stay `WARNING`/`ERROR`, so a quiet run is never a silent one.
- argv is parsed by argparse and nothing else — command lookup, the global `-d`, both help
  pages and the stop on a bad call are argparse's own, even where that costs control over
  the exact wording. A bad call simply stops: an exit code only says "not ok", no meaning
  is attached to which non-zero number it is.
- Markdown rules live once in `src/html_to_markdown.py`: paragraphs plus h1-h3 as headings,
  h4 and deeper flattened, everything else (lists, tables, quotes, media, teasers, share
  and promo boxes, site islands) dropped.

## Known defect, deliberately unfixed

The article id is the first 12 characters of base64(title), which encodes only the first 9
bytes. Two same-minute items with a shared title prefix therefore map to one file name and
the second article is silently never fetched — reproducible in the NDR feed
("Nachrichten aus dem Studio Lüneburg" / "… Osnabrück"). Do not fix this without an
instruction. If cross-feed identity or an article database becomes part of the work (the
daily-summary goal), settle it first.

## Repository layout notes

- Trunk is `main`, remote `origin` = `https://github.com/BumBelDumBel/news-scraper.git`.
- Ignored and never staged: `export/` (generated output), `.venv/`, caches, `.idea/`,
  `tasks/` (task working notes, rules_of_work.md 1c).
- There is no separate specification document: the code is the specification. This file and
  `README.md` carry what a maintainer must not break; architecture prose is still to come in
  `docs/`.


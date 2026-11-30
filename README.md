# News Scraper

Scrapes the RSS feeds listed in `config.json`, saving every article as one UTF-8 markdown file under
`export/<feed>/`. Python only; `uv sync` sets up the environment.

## Run

```bash
python main.py scrape -a                    # every feed in config.json
python main.py scrape -o "ts ndr"           # only these feed ids
python main.py scrape -l de -c tech         # German AND tech feeds
python main.py -v scrape -a                 # plus the per-article detail
python main.py -h                           # the selectors, then the commands
```

`-o`, `-l` and `-c` combine with AND, space separated values inside one flag are OR'd, `-a` is the neutral
element and a repeated flag replaces its previous value. `-v`/`--verbose` is global and goes before the
command. A run that could not happen as asked — bad call, unreadable config, unknown feed id, feed without a
scraper — says so and stops; a scraper failure on one article, an unreachable feed or "no feed matches" only
logs a warning. Without `-v` the console shows one line per feed plus the closing summary, and warnings or
errors whenever something went wrong.

## Checks and tests

```bash
uv run ruff check .                 # lint gate, configured in pyproject.toml
uv run pytest -o addopts=""         # addopts is "-q"; this still prints the count
```

The suite is offline: it runs on the saved feeds and article pages in `test/fixtures/` and never touches the
network. Refresh them with `uv run python tools/make_fixtures.py [--only <slug>]`; live scraping of your own
is verification, one run per feed, never a loop.

## Output

```
export/tagesschau/2026-11-28 17-30 VGFnZXNzY2hh.md
```

`YYYY-MM-DD hh-mm` is the publish date **in the feed's own timezone** (`:` is illegal in Windows file names,
hence the dash). The id is the first 12 characters of the UTF-8 title base64 encoded with every `+`, `/` and
`=` replaced by `0`. Each file starts with `# <RSS item title>`, then the article body: paragraphs and
headings h1-h3, h4 and deeper flattened to text, everything else dropped. An existing file is never
re-fetched or overwritten, so a repeat run issues almost no HTTP requests.

## Adding a site

1. Add an entry to `config.json` (`name`, `id`, `lang`, `category`, `link`).
2. Create `src/scrapers/<slug>.py` subclassing `ArticleScraper` with class variables only — container, drop
   selectors, site specifics in the docstring. The slug is the feed name lowercased, spaces and hyphens as
   underscores, accents dropped; the registry finds the module by itself.
3. Save a feed and an article page as fixtures and add a test module.

`AGENTS.md` holds the constraints the code cannot show, and each module's docstring explains that module.

# News Scraper

Scrapes the RSS feeds listed in `config.json`, saving every article as one UTF-8 markdown file under
`export/<feed>/` and keeping the manifest of all of them in `export/index.json`. Python only; `uv sync`
sets up the environment. Feeds are scraped in parallel, one thread per feed; the items of one feed are
fetched one after the other, so one slow or blocked feed only delays itself.

## Run

```bash
python main.py scrape -a                    # every feed in config.json
python main.py scrape -o "ts ndr"           # only these feed ids
python main.py scrape -l de -c tech         # German AND tech feeds
python main.py list                         # table: index, published, feed, title
python main.py list -s                      # just index and title
python main.py list -t 8 -o "ts"            # only the last 8 hours of tagesschau
python main.py remove -t 24                 # drop everything older than 24 hours
python main.py get 0 3                      # print two articles, split by a dashed line
python main.py -v scrape -a                 # plus the per-article detail
python main.py -h                           # the selectors, then the commands
```

`-o`, `-l` and `-c` combine with AND, space separated values inside one flag are OR'd, `-a` is the neutral
element and a repeated flag replaces its previous value. `-t` takes hours. `-v`/`--verbose` is global and
goes before the command. A run that could not happen as asked — bad call, unreadable config, unknown feed
id, feed without a scraper — says so and stops; a scraper failure on one article, an unreachable feed or
"no feed matches" only logs a warning. Without `-v` the console shows one line per feed plus the closing
summary, and warnings or errors whenever something went wrong.

## Checks and tests

```bash
uv run ruff check .                 # lint gate, configured in pyproject.toml
uv run pytest -o addopts=""         # addopts is "-q"; this still prints the count
```

The suite is offline: it runs on the saved feeds and article pages in `test/fixtures/` and never touches the
network. Refresh them with `uv run python tools/make_fixtures.py [--only <slug>]`; live scraping of your own
is verification, one run per feed, never a loop.

## Storage

```
export/tagesschau/e06d28a0-6200-4513-9ff9-e5442d57c58c.md
export/index.json
```

Article files are named by uuid4 and carry no metadata. The metadata is in `index.json`: a JSON array of
`{"title", "source", "link", "file", "pubDate"}` where `source` is the feed slug, `file` the uuid without
extension (the article sits at `export/<source>/<file>.md`), and `pubDate` ISO-8601 **UTC**. An article's
index is its position in that list — what `list`, `get` and `remove` show and take. Dedup is the `link`: a
link already in the manifest is never fetched again, and the manifest is rewritten once per scrape run,
after all feeds. A `.md` file the manifest does not know is an orphan: every run counts them in a warning,
and `list --orphans` / `remove --orphans` show and delete them. Each file starts with `# <RSS item title>`,
then the article body: paragraphs and headings h1-h3, h4 and deeper flattened to text, everything else
dropped.

## Adding a site

1. Add an entry to `config.json` (`name`, `id`, `lang`, `category`, `link`).
2. Create `src/scrapers/<slug>.py` subclassing `ArticleScraper` with class variables only — container, drop
   selectors, site specifics in the docstring. The slug is the feed name lowercased, spaces and hyphens as
   underscores, accents dropped; the registry finds the module by itself.
3. Save a feed and an article page as fixtures and add a test module.

`AGENTS.md` holds the constraints the code cannot show, and each module's docstring explains that module.

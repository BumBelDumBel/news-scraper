# News Scraper

Scrapes the RSS feeds listed in `config.json` and saves every article as one
UTF-8 markdown file under `export/<feed>/`. Python only.

## Setup

```bash
uv sync
```

Runtime dependencies are `requests` and `beautifulsoup4`; the feeds themselves
are parsed with the stdlib `xml.etree.ElementTree` (RSS 2.0 and Atom). `pytest`
is dev-only.

## Run

```bash
python main.py scrape -a                    # every feed in config.json
python main.py scrape -o "ts ndr"           # only these feed ids
python main.py scrape -l de -c tech         # German AND tech feeds
python main.py scrape -c "politics local"   # politics OR local feeds
python main.py -h                           # list the commands
python main.py scrape -h                    # the scrape selectors
python main.py -v scrape -a                 # add the per-article detail
```

`-o`, `-l` and `-c` combine with AND, the space separated values inside one flag
are OR'd, `-a` is the neutral element and a repeated flag replaces its previous
value. A run that could not happen as asked - bad call, unreadable config, an
unknown feed id, a feed without a scraper - says so and stops; per-article
scraper failures, an unreachable feed and "no feed matches" only log a warning.
`-v`/`--verbose` is a global flag and goes before the command.

By default the console shows one line per feed plus the closing summary, and a
warning or error whenever something went wrong. `-v` adds the DEBUG lines with
the per-article detail: saved, already on disk, or skipped as a non-article page.

## Output

```
export/tagesschau/2026-11-28 17-30 VGFnZXNzY2hh.md
```

`YYYY-MM-DD hh-mm` is the publish date **in the feed's own timezone** (`:` is
illegal in Windows file names, hence the dash). The id is the first 12
characters of the UTF-8 title base64 encoded with every `+`, `/` and `=`
replaced by `0`. Each file starts with `# <RSS item title>`, followed by the
article body: paragraphs and headings h1-h3, h4 and deeper flattened to text,
lists, tables, quotes, media, teasers, bylines and share blocks dropped.

An existing file is never re-fetched or overwritten, so a repeat run issues
almost no HTTP requests.

## Tests

```bash
uv run pytest
```

The suite is offline: it runs against the saved feeds and article pages in
`test/fixtures/` and never touches the network. Refresh the fixtures with
`python tools/make_fixtures.py` (that script does hit the network).

## Adding a site

1. Add an entry to `config.json` (`name`, `id`, `lang`, `category`, `link`).
2. Create `src/scrapers/<slug>.py` — the slug is the feed name lowercased with
   spaces/hyphens turned into underscores and accents dropped — subclassing
   `ArticleScraper` and stating the article container plus the drop selectors.
   The registry in `src/scrapers/__init__.py` picks it up automatically.
3. Save a feed and a page as fixtures and add a test module.

## Split articles (ComputerBase)

ComputerBase spreads long tests over several pages. Its scraper states that with
`next_page_selector`, and the base class then follows the `rel="next"` chain and
appends the body of every page to one document — continuation pages contribute
their paragraphs and headings, their measurement tables and figures are dropped
like everywhere else. A page whose next-page link is broken counts as one failed
article; the rest of the feed is unaffected.

All four feeds in `config.json` are implemented, so `python main.py scrape -a` runs
the whole set. ComputerBase throttles a burst of requests with HTTP 429: the
single retry then waits for the site's own `Retry-After` header (capped at 20 s)
instead of retrying straight back into the same window.

## The Guardian

`https://www.theguardian.com/world/rss` (`-o guardian`, `-l en`). The feed text
is a teaser, so the article page is read; the body is the one `div` whose class
name contains `article-body`, and everything the site inserts there — figures,
"More on" related-article blocks, newsletter boxes, embedded polls — is a
`<figure>` or `<gu-island>` element and gets dropped. Rolling live blogs
(`.../live/...`) hold no single article and are counted as non-article pages.

The Guardian is also the one site that rejects a browser `User-Agent` (403) and
answers the plain library one (200), so `src/fetcher.py` keeps a per-host
User-Agent table.

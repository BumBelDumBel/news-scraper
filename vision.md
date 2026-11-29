# News Scraper
The vision of this project is to create a scraper, that is given an RSS feed and returns a list of .md files containing each article.
The scripts are written solely in python. No bash scripting or any other languages allowed.

## Configuration

The repo has a JSON config file (`config.json` at repo root, fixed path — no `--config` flag) containing links to RSS feeds. The file is a bare top-level array of feed objects.

Here is the RSS entry example for computerbase.de, tagesschau.de and ndr.de:

```json
[
  {
    "name": "ComputerBase",
    "id": "cb",
    "lang": "de",
    "category": ["tech", "gaming"],
    "link": "https://www.computerbase.de/rss/news.xml"
  },
  {
    "name": "Tagesschau",
    "id": "ts",
    "lang": "de",
    "category": ["politics"],
    "link": "https://www.tagesschau.de/infoservices/alle-meldungen-100~rss2.xml"
  },
  {
    "name": "NDR",
    "id": "ndr",
    "lang": "de",
    "category": ["local"],
    "link": "https://www.ndr.de/nachrichten/niedersachsen/index~rss2.xml"
  }
]
```

### Identity rules (two different identifiers — do not mix them up)
| Where | Which field | Example |
|---|---|---|
| `-o` selector on the CLI | `id` | `-o "cb ts"` |
| scraper module file name | slug of `name` | `Tagesschau` → `src/scrapers/tagesschau.py` |
| export folder | slug of `name` | `export/tagesschau/` |

The **slug** is the feed name lowercased, with spaces and hyphens turned into underscores and accents dropped: `Spiegel Online` → `spiegel_online.py` and `export/spiegel_online/`.

`id` is never used for file or module names. Feeds are matched on `id` for `-o`, on `lang` for `-l`, on `category` for `-c` (OR semantics: a feed matches if it carries any of the given languages/categories).

## Calling the application

The application is run by typing "python main.py" and giving any of the following arguments:
- `-a`, `--all` will initiate the webscraper to scrape all given RSS feeds.
- `-o`, `--only "<space separated ids>"` will only run the id that are given. I.e. if `python main.py -o "cb ts"` is called, only tagesschau and computerbase are scraped, but no other RSS feed from the config file
- `-l`, `--language "<space separated languages>"` will only run RSS feeds that match any of the given languages
- `-c`, `--category "<space separated categories>"` will only run RSS feeds that match any of the given categories
- `-h`, `--help` will show the help page showing the command line arguments above

When no argument is provided, the program will show an info that you must provide command line arguments and then show the help page.
**Selectors combine freely and act as an AND**: `-o`, `-l` and `-c` are filters and a feed is chosen only if it satisfies **every** flag that was given; within one flag the space separated values are OR'd. `-a` means "all feeds" and is therefore the neutral element — `-a -l de` behaves exactly like `-l de`. A repeated flag overrides its earlier value, so put all values of one filter in a single quoted string.
Examples: `-l de -c tech` -> German tech feeds only, no English tech feeds and no other German feeds. `-o "ts ndr" -c politics` -> Tagesschau only, because NDR is `local`. `-o "cb ts" -l en` -> nothing.
An unknown `-o` id aborts with a message like `"'es' is not a valid id"`, listing the known ids — ids are a closed set read from the config. `-l` and `-c` take any string (open vocabularies). If the combination of filters selects no feed, log a warning naming the filters used (e.g. `"no feed matches category 'finance'"`) and exit 0.

## Application Flow
When the application is started, the following is happening in order:
1. The commandline arguments are evaluated
2. The config file is read and the RSS feeds that match our selectors are chosen
3. **Pre-flight check:** every selected feed is verified to have a scraper implementation. If one is missing, log the error and stop *before anything is scraped* — no half-finished run.
4. For every feed item the target file name is computed from the RSS data alone (timestamp + title). If that file already exists the article is **skipped before it is fetched**, and an info is logged — a repeat run therefore issues almost no HTTP requests (tagesschau 40 + NDR 84 items).
5. Each remaining RSS feed item is passed to individualized scraper for each of the websites.
6. The scrapers then return the raw markdown text to a saver, which saves it in a folder named after the website as an .md file.

## Components & File Structure
This is what the file structure should look like:

```
- export/                     # generated output, git-ignored
    - tagesschau/
        - 2026-11-28 17-30 <article-id>.md
        - ...
    - ...
- test/
    - fixtures/               # saved RSS XML + article HTML, committed
    - test_rss_reader.py
    - test_saver.py
    - test_tagesschau.py
    - ...
- src/
    - scrapers/
        - __init__.py         # registry / factory: feed name -> scraper class
        - tagesschau.py
        - computerbase.py
        - ndr.py
    - scraper.py              # abstract scraper interface
    - rss_reader.py           # handles RSS 2.0 + Atom
    - cli.py
    - saver.py
    - logger.py
- main.py
- config.json
- .gitignore
```

`scrapers/__init__.py` is added so the scraper registry can resolve implementations instead of relying on an if/elif chain.

The individual .py files are up to you and your implementation, this is just a recommendation based on the components this application is made of.

Here are a few further implementation hints, break them if you have a solution that is more elegant, but **inform me about the changes you are making, and especially why you are making them**:
- The main.py orchestrates the workflow, and connects the individual components into a sequence.
- the cli.py reads the commandline arguments
- The rss_reader.py reads the RSS files and filters the individual RSS feeds
- The scraper.py defines a interface which all individual scrapers implement
    - The individual scrapers are identified and called by the lowercased RSS feed name as stated in the config.json.
- the saver.py saves the given markdown file in the correct directory with the correct name
    - If a file name already exists, skip this file and log an info.
- the logger.py is just a simple logger with prettified output like color coding

Other important information:
- The .md files are saved in the following format: **`YYYY-MM-DD hh-mm <article-id>.md`** (e.g. article "Tagesschau" → base64 `VGFnZXNzY2hhdQ==` → id `VGFnZXNzY2hh` → `2026-11-28 17-30 VGFnZXNzY2hh.md`)
    - The `<article-id>` is calculated the following way: take the **RSS item title** (trimmed, inner whitespace collapsed to single spaces), encode it as UTF-8, base64 encode that, **replace every `+`, `/` and `=` with `0`**, then keep only the **first 12 characters**. That is your ID.
        - The substitution keeps the ID free of path-hostile characters while avoiding underscores and hyphens (a deliberate choice over url-safe base64). 12 base64 characters carry ~72 bits, so collisions between two different articles are negligible in practice.
    - The timestamp is the published time given in the RSS feed item, in the feed's own timezone (both sites publish in CET/CEST) — **not** converted to UTC or to the machine's local time.
    - If an RSS item has no usable publish date, skip that item and log a warning: the file name cannot be built without it.
    - The articles are saved into a folder named after the lowercased RSS feed name as stated in the config.json.
    - The export tree is generated output and is never committed (`.gitignore` covers `export/`).
- You do not need to preserve any links from the articles. Just the text (generally found in `<p>` blocks) and the headlines (<h1>, <h2>, <h3>), which are then translated into # as per markdown specification.
- Each file starts with `# <title>` using the **RSS item title**, followed by the body in document order. One title source for both the heading and the article-id, so a re-run always lands on the same file name.
- The page's own `<h1>` is **not** used: on tagesschau it is a two-part headline (`Verschoben wegen Unwetters` + line break + the real title) that differs from the RSS title, and NDR pages carry several `<h1>` elements (e.g. "Mehr Nachrichten aus Niedersachsen").
- Also ignore any images, videos, audios, captions, recommendations, comments, metadata (like authors, published time, source, tags, etc.). That includes `<ul>`/`<li>` lists, tables and blockquotes, navigation and cookie banners, and related-article blocks; inline markup (`<strong>`, `<em>`, `<a>`) is flattened to plain text.
- Extraction must be **scoped to the article container** of each site, never "every `<p>` on the page": tagesschau's page source contains the complete navigation menu and JSON-LD video metadata as text, NDR appends a second `<h1>` and a related-articles block. Each scraper defines its own body container and drops navigation, cookie banners, newsletter/WhatsApp promos, "Mehr zum Thema" and comment sections.
- Both sites are server-rendered: a plain HTTP GET returns the full article text — no JavaScript rendering, no consent wall, no paywall. `requests` + `beautifulsoup4` is enough, no headless browser.
- The feed's `description` / `content:encoded` holds only a teaser ending in "[ mehr ]" (130-250 chars), so the article page itself has to be fetched; the feed supplies title, publish date and link only.
- `<h4>` and deeper are flattened to plain paragraph text. Output files are UTF-8, one blank line between blocks.
- Articles are fetched sequentially, one request per item link, with a connect/read timeout (10 s), one retry on transient network errors, and a normal browser `User-Agent` (some sites reject the default python one).
    - There is no politeness delay between requests.
    - Exception: when a site answers 429/503 (ComputerBase throttles a burst of articles), the single retry waits for the site's own `Retry-After` header instead of hammering right back into the same window; the wait is capped at 20 s.
- You are free to add any .py files and scripts you need.
- Use object-oriented programming. Use SOLID and Clean Code principles. Abstract code if you can and it seems reasonable, strive to write elegant, readable, maintanable and extendable code.
- Test your code by writing tests and tests files. **pytest** is the de-facto standard for python testing and is used here.
    - Tests run **offline** against committed fixtures in `test/fixtures/`: real RSS XML and real article HTML, saved once from tagesschau.de, ndr.de, computerbase.de and theguardian.com. No test hits the network, so the suite is deterministic and works without internet.
- Create environments using uv, if you need to install any packages. Try to keep the project dependencies lean.
    - Runtime deps: `requests` + `beautifulsoup4`. The feed itself is parsed with the stdlib (`xml.etree.ElementTree`, RSS 2.0 + Atom) instead of `feedparser`, to stay lean. `pytest` stays a dev-only dependency.
- Scrapers exist for tagesschau.de, ndr.de, computerbase.de and theguardian.com (the fourth feed, `https://www.theguardian.com/world/rss`, `lang: en`, `category: world`).
    - computerbase.de stretches long articles over several pages (`.../seite-2`), so its scraper declares a next-page selector and the pages are followed and appended, one document per article.
    - theguardian.com: the feed holds a teaser only, the body lives in the one `div` whose class contains `article-body` (the site's class names are generated hashes), and its related-article/newsletter islands (`gu-island`) are dropped. Its rolling `.../live/...` pages hold no single article and count as non-articles.
    - theguardian.com answers a browser `User-Agent` with 403 and the plain library one with 200 — the reverse of the rule above — so the fetcher keeps a per-host User-Agent table.

## Error Handling
A few notes about error handling:
- If any kind of wrongful input is passed as cli arguments (like a language or id that doesn't exist), show a warning like "'es' is not a valid id" and then stop the application
- If a scraper fails scraping an article, log a warning, but continue running the application.
- If the saver fails post an error message, but continue running the program.
- If rss_reader or cli fail (unreadable/invalid config file, bad arguments), post a fatal error message then stop the program.
- If a **single feed** cannot be loaded (timeout, HTTP error, malformed XML), log an error naming that feed and continue with the rest — one unreachable site must not kill the run. Only a failure of the reader/cli component itself is fatal.
- If a specified rss feed does not have a scraper attached to it, log an error and **stop the program immediately** — checked up front, before the first feed is scraped.
- Exit codes for scripting -> 0 on success, 1 on user/config errors; per-article scraper failures, an unreachable feed and "no feed matches" still exit 0
- The computerbase feed is **Atom**, the other two **RSS 2.0**: `rss_reader` parses both shapes (`<entry>` vs `<item>`, ISO-8601 vs RFC-822 dates, `link href` attribute vs `<link>` text).

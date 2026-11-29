"""News scraper package.

The application is a short pipeline of small components:

    cli          -> parse and validate the command line arguments
    rss_reader   -> read config.json, filter feeds, parse RSS 2.0 / Atom
    fetcher      -> one HTTP GET with timeout, retry and a browser User-Agent
    scrapers/*   -> one scraper per website, all implementing scraper.ArticleScraper
    saver        -> turn a feed item into a file name and write the markdown

main.py connects them in that order; naming.py and logger.py are shared helpers.
"""

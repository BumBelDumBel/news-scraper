"""One place for HTTP: timeout, retry and headers, shared by feeds and articles.

One request is given ``DEFAULT_TIMEOUT_SECONDS`` and a single retry. Statuses in
``RATE_LIMIT_STATUSES`` mean "slow down": the wait named by ``Retry-After`` is
honoured, capped at ``MAX_RETRY_WAIT_SECONDS`` so a run still finishes. Hosts
that reject a browser ``User-Agent`` are served their own from
``PER_HOST_USER_AGENT`` instead.

One instance serves every feed thread: the app only does plain GETs with fixed
headers and keeps no cookie state, so the session's documented thread
unsafety - cookie and header mutation - cannot bite; urllib3's connection pool
is internally locked.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from importlib.metadata import version as package_version
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

import requests

if TYPE_CHECKING:  # only needed for the constructor annotation
    from src.logger import Logger

#: Some news sites answer the default 'python-requests/...' agent with 403.
DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
DEFAULT_TIMEOUT_SECONDS = 10
#: Status codes that mean "slow down" rather than "this page is gone".
RATE_LIMIT_STATUSES = (429, 503)
#: A site may ask for a long pause; a run should still finish.
MAX_RETRY_WAIT_SECONDS = 20.0
DEFAULT_RETRY_WAIT_SECONDS = 5.0
#: The Guardian turns the usual rule around: every "Mozilla/5.0 ..." client is
#: answered with 403, while the plain library User-Agent gets 200. Keyed by host
#: without the leading "www.".
PER_HOST_USER_AGENT = {"theguardian.com": "python-requests/" + package_version("requests")}


def user_agent_for(url: str) -> str | None:
    """The User-Agent a host insists on, or None for the browser default."""
    host = urlsplit(url).netloc.lower().removeprefix("www.")
    for name, agent in PER_HOST_USER_AGENT.items():
        if host == name or host.endswith("." + name):
            return agent
    return None


class FetchError(Exception):
    """A URL could not be downloaded, even after the retry."""


def retry_wait(response: requests.Response | None) -> float:
    """Seconds to wait before the retry, as the site itself asks.

    ComputerBase answers a burst of article requests with 429 Too Many
    Requests, and an immediate retry lands inside the same window. For those
    answers the Retry-After header is obeyed (capped at
    MAX_RETRY_WAIT_SECONDS); every other failure is retried straight away.
    """
    if response is None or response.status_code not in RATE_LIMIT_STATUSES:
        return 0.0
    header = str(response.headers.get("Retry-After") or "").strip()
    try:
        seconds = float(header)
    except ValueError:
        seconds = DEFAULT_RETRY_WAIT_SECONDS
    return min(max(seconds, 0.0), MAX_RETRY_WAIT_SECONDS)


class Fetcher:
    """Thin wrapper around ``requests`` that always answers with raw bytes.

    Bytes (not ``response.text``) are returned on purpose: ``requests`` guesses
    ISO-8859-1 for ``application/xml`` without a charset, while both the XML
    parser and BeautifulSoup detect the encoding from the document itself.
    """

    def __init__(self, timeout: float = DEFAULT_TIMEOUT_SECONDS, retries: int = 1,
                 session: requests.Session | None = None, logger: Logger | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self._timeout = timeout
        self._retries = max(0, retries)
        self._session = session if session is not None else requests.Session()
        self._session.headers.update({
            "User-Agent": DEFAULT_USER_AGENT,
            "Accept-Language": "de-DE,de;q=0.9,en;q=0.6",
        })
        self._logger = logger
        self._sleep = sleep

    def get(self, url: str) -> bytes:
        last_error: Exception | None = None
        agent = user_agent_for(url)
        headers = {"User-Agent": agent} if agent else None
        for attempt in range(self._retries + 1):
            try:
                response = self._session.get(url, timeout=self._timeout, headers=headers)
                response.raise_for_status()
                return response.content
            except requests.RequestException as error:
                last_error = error
                if attempt >= self._retries:
                    break
                wait = retry_wait(getattr(error, "response", None))
                if self._logger is not None:
                    extra = f", waiting {wait:g} s" if wait else ""
                    self._logger.warning(
                        f"request failed ({error}), retrying "
                        f"{attempt + 1}/{self._retries}{extra}",
                        component="fetcher",
                    )
                if wait:
                    self._sleep(wait)
        raise FetchError(f"could not download {url}: {last_error}")

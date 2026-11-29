"""Fetcher: browser headers, the 10 s timeout and the single retry (no network)."""

import re

import pytest
import requests

from src.fetcher import (
    DEFAULT_RETRY_WAIT_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    DEFAULT_USER_AGENT,
    MAX_RETRY_WAIT_SECONDS,
    PER_HOST_USER_AGENT,
    Fetcher,
    FetchError,
    retry_wait,
    user_agent_for,
)
from src.logger import Logger


class FakeResponse:
    def __init__(self, content: bytes, status_code: int = 200,
                 headers: dict[str, str] | None = None) -> None:
        self.content = content
        self.status_code = status_code
        self.headers = dict(headers or {})

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} Error", response=self)


class FakeSession:
    """Stands in for requests.Session; hands out the prepared outcomes in order."""

    def __init__(self, *outcomes) -> None:
        self.headers: dict[str, str] = {}
        self.calls: list[tuple[str, float]] = []
        self.headers_sent: list[dict[str, str] | None] = []
        self._outcomes = list(outcomes)

    def get(self, url: str, timeout: float, headers: dict[str, str] | None = None):
        self.calls.append((url, timeout))
        self.headers_sent.append(headers)
        outcome = self._outcomes.pop(0) if self._outcomes else FakeResponse(b"last")
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    @property
    def attempts(self) -> int:
        return len(self.calls)


class TestNormalCase:
    def test_raw_bytes_are_handed_back_untouched(self):
        session = FakeSession(FakeResponse(b"<rss>w\xc3\xb6rks</rss>"))
        assert Fetcher(session=session).get("https://example.invalid/f.xml") == b"<rss>w\xc3\xb6rks</rss>"

    def test_the_documented_timeout_is_used_for_every_request(self):
        session = FakeSession(FakeResponse(b"a"), FakeResponse(b"b"))
        fetcher = Fetcher(session=session)
        fetcher.get("https://example.invalid/1")
        assert session.calls == [("https://example.invalid/1", DEFAULT_TIMEOUT_SECONDS)]
        assert DEFAULT_TIMEOUT_SECONDS == 10

    def test_a_browser_user_agent_is_sent_for_all_requests(self):
        session = FakeSession(FakeResponse(b"a"))
        Fetcher(session=session)
        assert session.headers["User-Agent"] == DEFAULT_USER_AGENT
        assert session.headers["User-Agent"].startswith("Mozilla/5.0")
        assert "python-requests" not in session.headers["User-Agent"]

    def test_the_caller_may_shorten_the_timeout(self):
        session = FakeSession(FakeResponse(b"a"))
        Fetcher(timeout=1.5, session=session).get("https://example.invalid/x")
        assert session.calls[0][1] == 1.5


class TestRetries:
    def test_one_transient_error_is_retried_and_then_succeeds(self):
        session = FakeSession(requests.ConnectionError("reset"), FakeResponse(b"okay"))
        logger = Logger(stream=_Null(), colour=False)
        assert Fetcher(session=session, logger=logger).get("https://example.invalid/x") == b"okay"
        assert session.attempts == 2

    def test_a_persistent_failure_raises_fetch_error_after_the_retry(self):
        session = FakeSession(requests.Timeout("read timed out"), requests.Timeout("read timed out"))
        with pytest.raises(FetchError,
                           match=re.escape("could not download https://example.invalid/x")):
            Fetcher(session=session).get("https://example.invalid/x")
        assert session.attempts == 2

    def test_an_http_error_status_is_a_failure_not_a_payload(self):
        session = FakeSession(FakeResponse(b"<html>404</html>", status_code=404),
                              FakeResponse(b"<html>404</html>", status_code=404))
        with pytest.raises(FetchError):
            Fetcher(session=session).get("https://example.invalid/gone")
        assert session.attempts == 2

    def test_a_retried_request_is_logged_as_a_warning(self):
        buffer = _Capturing()
        session = FakeSession(requests.ConnectionError("reset"), FakeResponse(b"x"))
        Fetcher(session=session, logger=Logger(stream=buffer, colour=False)).get("https://example.invalid/x")
        assert "retrying 1/1" in buffer.value

    def test_retries_can_be_switched_off(self):
        session = FakeSession(requests.ConnectionError("reset"))
        with pytest.raises(FetchError):
            Fetcher(session=session, retries=0).get("https://example.invalid/x")
        assert session.attempts == 1

    def test_negative_retry_counts_are_clamped_to_zero(self):
        session = FakeSession(requests.ConnectionError("reset"))
        with pytest.raises(FetchError):
            Fetcher(session=session, retries=-3).get("https://example.invalid/x")
        assert session.attempts == 1


class TestRateLimit:
    """ComputerBase throttles a burst of articles with 429 answers."""

    URL = "https://example.invalid/artikel"

    def test_a_429_retry_waits_as_long_as_the_site_asks(self):
        waits: list[float] = []
        session = FakeSession(FakeResponse(b"", 429, {"Retry-After": "7"}),
                              FakeResponse(b"article"))
        body = Fetcher(session=session, sleep=waits.append).get(self.URL)
        assert body == b"article"
        assert waits == [7.0] and session.attempts == 2

    def test_a_429_without_retry_after_waits_the_default_time(self):
        waits: list[float] = []
        session = FakeSession(FakeResponse(b"", 429), FakeResponse(b"article"))
        Fetcher(session=session, sleep=waits.append).get(self.URL)
        assert waits == [DEFAULT_RETRY_WAIT_SECONDS]

    def test_a_503_is_a_slow_down_as_well(self):
        waits: list[float] = []
        session = FakeSession(FakeResponse(b"", 503, {"Retry-After": "3"}),
                              FakeResponse(b"article"))
        Fetcher(session=session, sleep=waits.append).get(self.URL)
        assert waits == [3.0]

    def test_an_absurd_wait_is_cut_down_instead_of_stalling_the_run(self):
        waits: list[float] = []
        session = FakeSession(FakeResponse(b"", 429, {"Retry-After": "3600"}),
                              FakeResponse(b"article"))
        Fetcher(session=session, sleep=waits.append).get(self.URL)
        assert waits == [MAX_RETRY_WAIT_SECONDS]

    def test_a_missing_page_is_retried_without_any_wait(self):
        waits: list[float] = []
        session = FakeSession(FakeResponse(b"", 404), FakeResponse(b"", 404))
        with pytest.raises(FetchError):
            Fetcher(session=session, sleep=waits.append).get(self.URL)
        assert waits == []

    def test_a_network_error_has_no_response_to_read_a_wait_from(self):
        assert retry_wait(None) == 0.0

    def test_the_waiting_retry_is_named_in_the_log(self):
        buffer = _Capturing()
        session = FakeSession(FakeResponse(b"", 429, {"Retry-After": "2"}),
                              FakeResponse(b"article"))
        Fetcher(session=session, logger=Logger(stream=buffer, colour=False),
                sleep=lambda _s: None).get(self.URL)
        assert "retrying 1/1, waiting 2 s" in buffer.value


class TestPerSiteUserAgent:
    """The Guardian answers 403 to a browser client and 200 to the library one."""

    GUARDIAN = "https://www.theguardian.com/world/rss"
    LIBRARY_AGENT = PER_HOST_USER_AGENT["theguardian.com"]

    def test_the_guardian_is_served_the_library_agent(self):
        assert user_agent_for(self.GUARDIAN) == self.LIBRARY_AGENT
        assert user_agent_for("https://content.theguardian.com/x") == self.LIBRARY_AGENT

    def test_other_hosts_keep_the_browser_agent(self):
        assert user_agent_for("https://www.tagesschau.de/x.xml") is None
        assert user_agent_for("https://nottheguardian.com/x") is None

    def test_the_overridden_agent_is_sent_only_for_that_host(self):
        session = FakeSession(FakeResponse(b"a"), FakeResponse(b"b"))
        fetcher = Fetcher(session=session)
        fetcher.get(self.GUARDIAN)
        fetcher.get("https://www.ndr.de/nachrichten/index~rss2.xml")
        assert session.headers_sent[0] == {"User-Agent": self.LIBRARY_AGENT}
        assert session.headers_sent[1] is None
        assert session.headers["User-Agent"] == DEFAULT_USER_AGENT

    def test_a_host_needing_its_own_agent_still_gets_the_retry(self):
        waits: list[float] = []
        session = FakeSession(FakeResponse(b"", 429, {"Retry-After": "1"}),
                              FakeResponse(b"article"))
        assert Fetcher(session=session, sleep=waits.append).get(self.GUARDIAN) == b"article"
        assert session.headers_sent == [{"User-Agent": self.LIBRARY_AGENT},
                                        {"User-Agent": self.LIBRARY_AGENT}]


class _Null:
    def write(self, *_args):
        return None

    def isatty(self):
        return False


class _Capturing:
    def __init__(self) -> None:
        self.value = ""

    def write(self, text):
        self.value += text

    def isatty(self):
        return False

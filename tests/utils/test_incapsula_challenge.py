"""Incapsula's challenge page is recognised, never cached as a warm-up, and never hammered (2.1.0).

Observed on www.set.or.th on 2026-12-31, twice: the homepage answered HTTP 200 with a 212-byte page
loading ``/_Incapsula_Resource``, and the API then answered HTTP 403 with an 880-byte page (879 the
first time). Until 2.1.0 settfex logged that homepage visit as a successful warm-up, cached the
session for an hour, sent 4 requests per refused call, and raised a bare "HTTP 403".

**The pages here are SYNTHETIC.** Only the sizes, the statuses, the marker and the first 260
characters of the 403 page were kept from the observation, so the rest is a reconstruction. The IDs
are invented. When a full capture exists, commit it and replace these.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, Mock, patch

import pytest
from curl_cffi import requests as cr

from settfex.exceptions import FetchError, HTTPStatusError, ParseError, UnexpectedPageError
from settfex.services.set.holiday import get_holidays
from settfex.services.set.stock.highlight_data import get_highlight_data
from settfex.utils import session_manager
from settfex.utils.data_fetcher import AsyncDataFetcher, FetcherConfig
from settfex.utils.parsing import (
    _MAX_BLOCK_PAGE_BYTES,
    BlockedError,
    BlockedStatusError,
    BotChallengeError,
    looks_like_incapsula_page,
)
from settfex.utils.session_cache import SessionCache
from settfex.utils.session_manager import SessionManager

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
API_URL = "https://www.set.or.th/api/set/stock/CPALL/info"

#: SYNTHETIC: the HTTP 200 page the homepage answered with.
CHALLENGE_PAGE = (
    b'<html>\n<head>\n<META NAME="robots" CONTENT="noindex,nofollow">\n'
    b'<script src="/_Incapsula_Resource?SWJIYLWA=fake-resource-token">\n</script>\n'
    b"<body>\n</body></html>\n"
)
#: SYNTHETIC after the first 260 characters: the HTTP 403 page the API answered with.
REFUSAL_PAGE = (
    b'<html style="height:100%"><head><META NAME="ROBOTS" CONTENT="NOINDEX, NOFOLLOW">'
    b'<meta name="format-detection" content="telephone=no">'
    b'<meta name="viewport" content="initial-scale=1.0">'
    b'<meta http-equiv="X-UA-Compatible" content="IE=edge,chrome=1">'
    b'<script type="text/javascript" src="/_Incapsula_Resource?SWJIYLWA=fake-resource-token">'
    b'</script></head><body style="margin:0px;height:100%">'
    b'<iframe id="main-iframe" src="/_Incapsula_Resource?xinfo=fake-xinfo&incident_id=111-222">'
    b"Request unsuccessful. Incapsula incident ID: 111-222333</iframe></body></html>"
)
#: A genuine full page can load the same script. It is far larger than the cap.
HOMEPAGE = CHALLENGE_PAGE + b"<div>SET</div>" * _MAX_BLOCK_PAGE_BYTES
OK_JSON = b'{"symbol": "CPALL"}'

Answer = tuple[int, bytes]


def _response(status: int, body: bytes, url: str = API_URL) -> Mock:
    response = Mock()
    response.status_code = status
    response.content = body
    response.headers = {"Content-Type": "text/html", "Set-Cookie": "incap_ses_1=secret"}
    response.cookies = {"incap_ses_1": "secret"}
    response.url = url
    return response


class FakeSite:
    """Answers the homepage and the API from two scripts, and records every request."""

    def __init__(self, home: list[Answer], api: list[Answer]) -> None:
        self.home, self.api = home, api
        self.requests: list[str] = []

    def get(self, url: str, **_kwargs: object) -> Mock:
        is_home = url.endswith("/home")
        self.requests.append("home" if is_home else "api")
        script = self.home if is_home else self.api
        # The last answer repeats, so an unexpected extra request shows up in the count.
        return _response(*(script.pop(0) if len(script) > 1 else script[0]), url=url)


@pytest.fixture
def connect(tmp_path: Path) -> Any:
    """Build a SessionManager talking to a FakeSite, with a private on-disk cache."""
    made: list[tuple[SessionManager, SessionCache]] = []

    def _connect(site: FakeSite) -> SessionManager:
        manager = SessionManager(warmup_site="set", cache_dir=tmp_path)
        cache = SessionCache(cache_dir=tmp_path)
        manager._get_cache = AsyncMock(return_value=cache)  # type: ignore[method-assign]
        session = cr.Session()
        # A challenge sets cookies too, so there is always something the cache COULD save.
        session.cookies.set("incap_ses_1", "secret", domain=".set.or.th")
        session.get = site.get
        manager._session = session
        made.append((manager, cache))
        return manager

    yield _connect
    for manager, cache in made:
        manager.close()
        cache.close()


async def _cached(manager: SessionManager) -> Any:
    return (await manager._get_cache()).get(manager._cache_key)


class TestTheDetector:
    @pytest.mark.parametrize("page", [CHALLENGE_PAGE, REFUSAL_PAGE, b"\n  " + CHALLENGE_PAGE])
    def test_both_pages_are_recognised(self, page: bytes) -> None:
        assert looks_like_incapsula_page(page)

    @pytest.mark.parametrize(
        "body",
        [
            HOMEPAGE,
            OK_JSON,
            b'{"note": "/_Incapsula_Resource?x=1"}',
            b"<html><body>Service unavailable</body></html>",
            b"",
        ],
        ids=["full-page-with-the-script", "json", "json-naming-it", "other-html", "empty"],
    )
    def test_what_is_not_the_page(self, body: bytes) -> None:
        assert not looks_like_incapsula_page(body)

    def test_no_committed_fixture_trips_it(self) -> None:
        """A false positive would turn a real, captured answer into a BlockedError."""
        scanned = [
            path
            for path in (REPO_ROOT / "tests").rglob("*")
            if path.is_file() and path.suffix.lower() in {".html", ".htm", ".json", ".txt", ".xml"}
        ]
        assert scanned, "found no fixture files to scan"
        assert not [str(p) for p in scanned if looks_like_incapsula_page(p.read_bytes())]


class TestTheFetcher:
    @staticmethod
    async def _fetch(status: int, body: bytes, *, as_json: bool = False) -> tuple[Any, int]:
        """The outcome (a response or the exception) and how many requests it took."""
        fetcher = AsyncDataFetcher(FetcherConfig(max_retries=3, retry_delay=0.1))
        with patch.object(
            fetcher, "_make_request", AsyncMock(return_value=_response(status, body))
        ) as request:
            try:
                outcome: Any = await (fetcher.fetch_json if as_json else fetcher.fetch)(API_URL)
            except Exception as exc:  # noqa: BLE001 - the outcome under test
                outcome = exc
        return outcome, request.await_count

    @pytest.mark.parametrize("status", [403, 452])
    @pytest.mark.parametrize("as_json", [False, True], ids=["fetch", "fetch_json"])
    @pytest.mark.asyncio
    async def test_a_refusal_raises_once_and_is_not_retried(
        self, status: int, as_json: bool
    ) -> None:
        exc, requests = await self._fetch(status, REFUSAL_PAGE, as_json=as_json)
        assert type(exc) is BlockedStatusError
        assert (exc.status_code, exc.url, requests) == (status, API_URL, 1)
        assert "bot protection" in str(exc)

    @pytest.mark.asyncio
    async def test_a_challenge_under_200_is_a_bot_challenge(self) -> None:
        exc, requests = await self._fetch(200, CHALLENGE_PAGE, as_json=True)
        assert type(exc) is BotChallengeError
        assert (exc.status_code, requests) == (200, 1)

    @pytest.mark.parametrize(
        ("status", "body"),
        [(403, b'{"message": "Forbidden"}'), (404, REFUSAL_PAGE), (500, REFUSAL_PAGE)],
        ids=["403-without-the-page", "404-with-it", "500-with-it"],
    )
    @pytest.mark.asyncio
    async def test_other_answers_are_reported_as_before(self, status: int, body: bytes) -> None:
        response, _ = await self._fetch(status, body)
        assert response.status_code == status
        exc, _ = await self._fetch(status, body, as_json=True)
        assert type(exc) is HTTPStatusError

    @pytest.mark.parametrize(
        "handler",
        [HTTPStatusError, FetchError, BlockedError, UnexpectedPageError, ParseError],
        ids=lambda h: h.__name__,
    )
    @pytest.mark.asyncio
    async def test_old_and_new_handlers_catch_it(self, handler: type[Exception]) -> None:
        """HTTPStatusError and FetchError are what this answer raised before 2.1.0."""
        exc, _ = await self._fetch(403, REFUSAL_PAGE)
        assert isinstance(exc, handler)

    @pytest.mark.asyncio
    async def test_the_evidence_is_screened(self) -> None:
        exc, _ = await self._fetch(403, REFUSAL_PAGE)
        for secret in (b"fake-resource-token", b"fake-xinfo", b"111-222"):
            assert secret not in exc.body
        assert looks_like_incapsula_page(exc.body), "the verdict must be reproducible"
        assert exc.headers == {"Content-Type": "text/html"}
        assert exc.set_cookie_names == ["incap_ses_1"]


class TestTheWarmUp:
    @pytest.mark.asyncio
    async def test_a_challenged_cold_session_costs_two_requests_and_is_not_cached(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        site = FakeSite(home=[(200, CHALLENGE_PAGE)], api=[(403, REFUSAL_PAGE)])
        manager = connect(site)
        response = await manager.get(API_URL)
        assert response.status_code == 403
        assert site.requests == ["home", "api"], "it was home, api, home, api until 2.1.0"
        assert await _cached(manager) is None

    @pytest.mark.asyncio
    async def test_an_endpoint_that_still_answers_is_served(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        site = FakeSite(home=[(200, CHALLENGE_PAGE)], api=[(200, OK_JSON)])
        assert (await connect(site).get(API_URL)).content == OK_JSON

    @pytest.mark.asyncio
    async def test_the_homepage_is_not_asked_again_within_a_minute_then_it_recovers(
        self, connect: Callable[[FakeSite], SessionManager], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        clock = [1000.0]
        monkeypatch.setattr(session_manager.time, "monotonic", lambda: clock[0])
        site = FakeSite(
            home=[(200, CHALLENGE_PAGE), (200, HOMEPAGE)],
            api=[(403, REFUSAL_PAGE), (403, REFUSAL_PAGE), (200, OK_JSON)],
        )
        manager = connect(site)
        await manager.get(API_URL)
        clock[0] += session_manager._CHALLENGE_REWARM_SECONDS - 1
        await manager.get(API_URL)
        await manager.ensure_initialized(force_warmup=True)
        assert site.requests == ["home", "api", "api"]

        clock[0] += 2
        assert (await manager.get(API_URL)).status_code == 200
        assert site.requests == ["home", "api", "api", "home", "api"]
        assert await _cached(manager) is not None

    @pytest.mark.asyncio
    async def test_a_stale_session_still_re_warms_once(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        """An expired cookie draws the same 403 page, and a fresh visit fixes that one."""
        site = FakeSite(home=[(200, HOMEPAGE)], api=[(403, REFUSAL_PAGE), (200, OK_JSON)])
        assert (await connect(site).get(API_URL)).status_code == 200
        assert site.requests == ["home", "api", "home", "api"]

    @pytest.mark.asyncio
    async def test_a_re_warm_that_draws_a_challenge_stops_there(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        site = FakeSite(home=[(200, HOMEPAGE), (200, CHALLENGE_PAGE)], api=[(403, REFUSAL_PAGE)])
        manager = connect(site)
        assert (await manager.get(API_URL)).status_code == 403
        assert site.requests == ["home", "api", "home"]
        assert await _cached(manager) is None, "the refused session must not stay cached"


MONTH = 30 * 24 * 3600


class TestAnAcceptedSessionIsKept:
    """2.2.0: it is replaced when the site refuses it, never because of its age.

    Measured on www.set.or.th on 2027-01-01: one session kept for 4 hours was accepted 8 times out
    of 8, while 10 of 13 new ones opened in between were challenged. The hourly renewal of 2.1.0
    would have given the working session up for one of those.
    """

    @pytest.mark.asyncio
    async def test_age_alone_does_not_replace_it(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        site = FakeSite(home=[(200, HOMEPAGE)], api=[(200, OK_JSON)])
        manager = connect(site)
        await manager.get(API_URL)
        manager._last_warmup_time -= MONTH
        await manager.get(API_URL)
        assert site.requests == ["home", "api", "api"]

    @pytest.mark.asyncio
    async def test_the_next_process_uses_it_whatever_its_age(
        self, connect: Callable[[FakeSite], SessionManager], monkeypatch: pytest.MonkeyPatch
    ) -> None:
        site = FakeSite(home=[(200, HOMEPAGE)], api=[(200, OK_JSON)])
        await connect(site).get(API_URL)
        now = time.time()
        monkeypatch.setattr(time, "time", lambda: now + MONTH)
        await connect(site).get(API_URL)
        assert site.requests == ["home", "api", "api"]

    @pytest.mark.asyncio
    async def test_an_explicit_cache_ttl_still_limits_the_age(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        site = FakeSite(home=[(200, HOMEPAGE)], api=[(200, OK_JSON)])
        manager = connect(site)
        manager.cache_ttl = 3600
        await manager.get(API_URL)
        manager._last_warmup_time -= 3599
        await manager.get(API_URL)
        manager._last_warmup_time -= 2
        await manager.get(API_URL)
        assert site.requests == ["home", "api", "api", "home", "api"]

    @pytest.mark.parametrize("failure", [(503, b"down"), None], ids=["http-503", "no-connection"])
    @pytest.mark.asyncio
    async def test_a_failed_warm_up_is_not_an_accepted_session(
        self, connect: Callable[[FakeSite], SessionManager], failure: Answer | None
    ) -> None:
        """It must be tried again as before 2.2.0, or one bad minute would last until a 403."""
        site = FakeSite(home=[failure or (200, HOMEPAGE), (200, HOMEPAGE)], api=[(200, OK_JSON)])
        manager = connect(site)
        if failure is None:
            with patch.object(site, "get", side_effect=OSError("reset")):
                assert manager._session is not None
                manager._session.get = site.get  # type: ignore[method-assign]
                await manager.ensure_initialized()
            manager._session.get = site.get  # type: ignore[method-assign]
        else:
            await manager.get(API_URL)
            await manager.get(API_URL)
            assert site.requests == ["home", "api", "api"], "an HTTP error is retried hourly"
            manager._last_warmup_time -= session_manager._FAILED_WARMUP_RETRY_SECONDS + 1
        site.requests.clear()
        await manager.get(API_URL)
        assert site.requests == ["home", "api"]
        assert await _cached(manager) is not None

    @pytest.mark.asyncio
    async def test_workers_refused_together_cause_one_homepage_visit(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        """Until 2.2.0 each of them threw away the session the one before it had opened."""
        workers = 6
        site = FakeSite(
            home=[(200, HOMEPAGE)], api=[(403, REFUSAL_PAGE)] * workers + [(200, OK_JSON)]
        )
        manager = connect(site)
        await manager.ensure_initialized()
        together = threading.Barrier(workers)
        answer = site.get

        def refused_together(url: str, **kwargs: object) -> Mock:
            response = answer(url, **kwargs)
            if response.status_code == 403:
                together.wait(timeout=10)
            return response

        assert manager._session is not None
        manager._session.get = refused_together  # type: ignore[method-assign]
        responses = await asyncio.gather(*(manager.get(API_URL) for _ in range(workers)))
        assert [r.status_code for r in responses] == [200] * workers
        assert site.requests.count("home") == 2, "the first visit and ONE replacement"
        assert await _cached(manager) is not None

    @pytest.mark.asyncio
    async def test_an_older_settfex_cannot_take_it_away(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        """2.1.0 and earlier delete their row after an hour; 2.0.1 may store a refused session."""
        site = FakeSite(home=[(200, HOMEPAGE)], api=[(200, OK_JSON)])
        manager = connect(site)
        old_key = "set_session_chrome120"
        cache = await manager._get_cache()
        cache.set(old_key, {"cookies": {"incap_ses_1": "challenged"}})
        await manager.get(API_URL)
        assert manager._cache_key != old_key
        assert site.requests == ["home", "api"], "the older version's session was not picked up"
        cache.delete(old_key)
        assert await _cached(manager) is not None

    def test_it_survives_a_second_event_loop(
        self, connect: Callable[[FakeSite], SessionManager]
    ) -> None:
        """An asyncio.Lock that was waited on in one loop raises RuntimeError in the next."""
        site = FakeSite(home=[(200, HOMEPAGE)], api=[(200, OK_JSON)])
        manager = connect(site)

        async def batch() -> None:
            manager._initialized = False
            manager.enable_cache = False
            await asyncio.gather(*(manager.get(API_URL) for _ in range(5)))

        for _ in range(2):
            asyncio.run(batch())
        assert site.requests.count("home") == 2


class TestTheServices:
    """The whole path, from a public ``get_*()`` to the fake site."""

    @pytest.mark.parametrize(
        "call",
        [lambda: get_highlight_data("CPALL"), lambda: get_holidays(2026)],
        ids=["highlight-data", "holidays-which-retry-a-bare-403"],
    )
    @pytest.mark.asyncio
    async def test_a_refused_call_says_so_after_two_requests(
        self, connect: Callable[[FakeSite], SessionManager], call: Callable[[], Any]
    ) -> None:
        site = FakeSite(home=[(200, CHALLENGE_PAGE)], api=[(403, REFUSAL_PAGE)])
        with (
            patch.object(
                session_manager, "get_session_for_url", AsyncMock(return_value=connect(site))
            ),
            pytest.raises(BlockedStatusError) as caught,
        ):
            await call()
        assert caught.value.status_code == 403
        assert site.requests == ["home", "api"]

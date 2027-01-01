"""At most 2 requests a second to each of SET, TFEX and Settrade, process-wide (2.2.0).

Most tests use 20 requests a second to stay short; the default rate has its own test.

The checks are lower bounds counted from BEFORE the first request: N requests cannot have gone out
in less than (N - 1) / rate. A busy machine only makes that longer, so it cannot fail them.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable, Iterator
from unittest.mock import AsyncMock, Mock, patch

import pytest

from settfex.utils import _pacing, session_manager
from settfex.utils._pacing import _PACED_DOMAINS as REAL_PACED_DOMAINS
from settfex.utils.data_fetcher import AsyncDataFetcher, FetcherConfig
from settfex.utils.session_manager import SessionManager
from tests.utils.test_incapsula_challenge import HOMEPAGE, OK_JSON, REFUSAL_PAGE, Answer, _response

SET_URL = "https://www.set.or.th/api/set/stock/CPALL/info"
TFEX_URL = "https://www.tfex.co.th/api/set/tfex/series/list"
SEC_URL = "https://market.sec.or.th/public/idisc/en/FinancialReport/FS"
FAST = 20.0
#: An event loop timer may fire this much early.
TIMER = 0.005


@pytest.fixture(autouse=True)
def _real_pacing(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(_pacing, "_PACED_DOMAINS", REAL_PACED_DOMAINS)
    _pacing._next_slot.clear()
    yield
    _pacing._next_slot.clear()


class TimedSite:
    """Answers from a function and records when each request was sent."""

    def __init__(self, answer: Callable[[str], Answer] | None = None) -> None:
        self.answer = answer or (lambda url: (200, HOMEPAGE if url.endswith("/home") else OK_JSON))
        self.sent: list[tuple[str, float]] = []
        self._lock = threading.Lock()

    def get(self, url: str, **_kwargs: object) -> Mock:
        with self._lock:
            self.sent.append(("home" if url.endswith("/home") else "api", time.monotonic()))
            return _response(*self.answer(url), url=url)

    @property
    def kinds(self) -> list[str]:
        return [kind for kind, _ in self.sent]

    def last_sent_after(self, started: float) -> float:
        return max(at for _, at in self.sent) - started


def _manager(site: TimedSite, warmup_site: str = "set") -> SessionManager:
    manager = SessionManager(warmup_site=warmup_site, enable_cache=False)
    manager._session = Mock(cookies=[])
    manager._session.get = site.get
    return manager


class TestTheDefault:
    def test_it_is_two_a_second(self) -> None:
        assert FetcherConfig().requests_per_second == 2.0
        assert _pacing.DEFAULT_REQUESTS_PER_SECOND == 2.0

    @pytest.mark.parametrize("bad", [-1, 101])
    def test_bounds(self, bad: float) -> None:
        with pytest.raises(ValueError, match="requests_per_second"):
            FetcherConfig(requests_per_second=bad)

    @pytest.mark.asyncio
    async def test_a_burst_with_no_settings_is_spread_out_warm_up_included(self) -> None:
        site = TimedSite()
        manager = _manager(site)
        started = time.monotonic()
        await asyncio.gather(*(manager.get(SET_URL) for _ in range(3)))
        assert site.kinds == ["home", "api", "api", "api"]
        assert site.last_sent_after(started) >= 3 / 2.0 - TIMER


class TestWhatIsPaced:
    @pytest.mark.parametrize(
        ("url", "domain"),
        [
            (SET_URL, "set.or.th"),
            ("https://weblink.set.or.th/dat/news/x.zip", "set.or.th"),
            (TFEX_URL, "tfex.co.th"),
            ("https://www.settrade.com/api/set-fund/x", "settrade.com"),
            (SEC_URL, None),
            ("https://gateway.api.bot.or.th/x", None),
            ("https://api.lcp.setgroup.or.th/x", None),
            ("https://notset.or.th/x", None),
            ("https://evil.example/?next=www.set.or.th", None),
        ],
    )
    def test_by_hostname(self, url: str, domain: str | None) -> None:
        assert _pacing._paced_domain(url, 2.0) == domain

    @pytest.mark.asyncio
    async def test_each_site_has_its_own_clock(self) -> None:
        started = time.monotonic()
        await asyncio.gather(
            _pacing.wait_for_slot(SET_URL, 1.0), _pacing.wait_for_slot(TFEX_URL, 1.0)
        )
        assert time.monotonic() - started < 1.0, "a shared clock would take a full second"

    @pytest.mark.asyncio
    async def test_zero_switches_it_off(self) -> None:
        site = TimedSite()
        manager = _manager(site)
        started = time.monotonic()
        await asyncio.gather(*(manager.get(SET_URL, requests_per_second=0) for _ in range(20)))
        assert time.monotonic() - started < 5, "20 requests at the default rate take 10 seconds"


class TestItIsShared:
    @pytest.mark.asyncio
    async def test_by_every_fetcher_with_or_without_a_session(self) -> None:
        site = TimedSite()
        manager = _manager(site)
        started = time.monotonic()
        with (
            patch.object(session_manager, "get_session_for_url", AsyncMock(return_value=manager)),
            patch("settfex.utils.data_fetcher.requests.get", site.get),
        ):
            await asyncio.gather(
                *(
                    AsyncDataFetcher(
                        FetcherConfig(requests_per_second=FAST, use_session=use_session)
                    ).fetch(SET_URL)
                    for use_session in [True, False] * 4
                )
            )
        assert len(site.sent) == 9
        assert site.last_sent_after(started) >= 8 / FAST - TIMER

    def test_by_threads_with_their_own_event_loops(self) -> None:
        sent: list[float] = []

        async def three() -> None:
            for _ in range(3):
                async with _pacing.turn(SET_URL, FAST):
                    await _pacing.wait_for_slot(SET_URL, FAST)
                sent.append(time.monotonic())

        started = time.monotonic()
        threads = [threading.Thread(target=lambda: asyncio.run(three())) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=10)
        assert len(sent) == 9
        assert max(sent) - started >= 8 / FAST - TIMER

    def test_a_finished_event_loop_is_forgotten(self) -> None:
        lock = _pacing.LoopLock()

        async def use() -> None:
            async with lock.current():
                pass

        for _ in range(5):
            asyncio.run(use())
        assert len(lock._locks) == 1


class TestARefusalInTheMiddleOfABatch:
    @pytest.mark.asyncio
    async def test_the_queue_waits_for_the_new_session(self) -> None:
        """Without the turn, the homepage visit would queue BEHIND the batch, and every request in
        front of it would still go out with the session the site has just refused."""
        batch = 12
        refused = threading.Event()

        def answer(url: str) -> Answer:
            if url.endswith("/home"):
                if site.kinds.count("home") > 1:
                    refused.clear()
                return 200, HOMEPAGE
            if site.kinds.count("api") == 3:
                refused.set()
            return (403, REFUSAL_PAGE) if refused.is_set() else (200, OK_JSON)

        site = TimedSite(answer)
        manager = _manager(site)
        responses = await asyncio.gather(
            *(manager.get(SET_URL, requests_per_second=FAST) for _ in range(batch))
        )
        assert [r.status_code for r in responses] == [200] * batch
        assert site.kinds.count("home") == 2
        # The third request is refused. A few more may leave before its answer is in; the rest wait.
        assert site.kinds.index("home", 1) <= 8, "the visit went to the back of the queue"


class TestTheReportedDuration:
    @pytest.mark.asyncio
    async def test_it_leaves_out_the_wait(self) -> None:
        """``elapsed`` says how long the site took; queueing is settfex's own doing."""
        site = TimedSite()
        manager = _manager(site)
        with patch.object(session_manager, "get_session_for_url", AsyncMock(return_value=manager)):
            fetcher = AsyncDataFetcher(FetcherConfig(requests_per_second=5))
            started = time.monotonic()
            answers = await asyncio.gather(*(fetcher.fetch(SET_URL) for _ in range(5)))
        assert time.monotonic() - started >= 1.0 - TIMER, "5 requests and the warm-up, 5 a second"
        # Their waits alone add up to 3 seconds.
        assert sum(a.elapsed for a in answers) < 1.5

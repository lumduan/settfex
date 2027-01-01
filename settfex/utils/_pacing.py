"""One request ceiling per SET Group site, shared by everything in the process (2.2.0).

SET, TFEX and Settrade are asked at most :data:`DEFAULT_REQUESTS_PER_SECOND` times a second each,
however many fetchers, services, event loops or threads the caller runs. The point is to be a light
visitor, not to get past anything: a site's bot protection decides on its own terms, and no link
between settfex's speed and a refusal has been found.

Every request counts, warm-ups and retries included. Other hosts are never paced here, and two
processes do not know about each other.

Two pieces, because a queue alone is not enough:

* :func:`turn` is the queue. Inside it a request waits for the session to be ready and then for its
  slot, so only the request at the front holds a slot. When the site refuses a session, everything
  behind the front waits for the replacement instead of being sent with the refused one.
* :func:`wait_for_slot` is the clock. A warm-up or a retry uses it without a turn, which puts it
  ahead of the queue.
"""

import asyncio
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from contextvars import ContextVar
from urllib.parse import urlsplit

#: The default ceiling for each site. ``FetcherConfig.requests_per_second`` overrides it.
DEFAULT_REQUESTS_PER_SECOND = 2.0

#: The registrable domains that are paced, each on its own clock.
_PACED_DOMAINS: tuple[str, ...] = ("set.or.th", "tfex.co.th", "settrade.com")


class LoopLock:
    """An ``asyncio.Lock`` for each event loop that asks for one.

    A single ``asyncio.Lock`` belongs to the first loop that has to WAIT on it, and raises
    ``RuntimeError`` in any other. A caller who runs ``asyncio.run()`` twice would hit that, because
    the objects holding these locks outlive a loop.
    """

    def __init__(self) -> None:
        self._guard = threading.Lock()
        self._locks: dict[asyncio.AbstractEventLoop, asyncio.Lock] = {}

    def current(self) -> asyncio.Lock:
        """The running loop's lock."""
        loop = asyncio.get_running_loop()
        with self._guard:
            lock = self._locks.get(loop)
            if lock is None:
                for finished in [known for known in self._locks if known.is_closed()]:
                    del self._locks[finished]
                lock = self._locks[loop] = asyncio.Lock()
            return lock


# A threading.Lock, not an asyncio one: it is held for a few instructions, never across an await,
# and it has to work for callers who run several event loops or threads.
_clock_lock = threading.Lock()
#: Domain -> the earliest monotonic time at which its next request may start.
_next_slot: dict[str, float] = {}
_queues: dict[str, LoopLock] = {domain: LoopLock() for domain in _PACED_DOMAINS}

_waited: ContextVar[float] = ContextVar("settfex_pacing_waited", default=0.0)


def host_in_domain(host: str, domain: str) -> bool:
    """True when ``host`` is ``domain`` itself or a subdomain of it (never a mere suffix)."""
    host = host.lower().lstrip(".")
    return host == domain or host.endswith("." + domain)


def seconds_waited() -> float:
    """Total time the current task has spent waiting here; subtract two readings."""
    return _waited.get()


def _paced_domain(url: str, requests_per_second: float) -> str | None:
    """The domain whose clock this request follows, or ``None`` when it is not paced."""
    if requests_per_second <= 0:
        return None
    host = urlsplit(url).hostname or ""
    return next((domain for domain in _PACED_DOMAINS if host_in_domain(host, domain)), None)


@asynccontextmanager
async def turn(url: str, requests_per_second: float) -> AsyncIterator[None]:
    """Hold the front of the queue for this URL's site, first come first served.

    Prepare the session and call :func:`wait_for_slot` inside, then send OUTSIDE it: requests may
    overlap, only their start times are spaced.
    """
    domain = _paced_domain(url, requests_per_second)
    if domain is None:
        yield
        return
    queued_at = time.monotonic()
    async with _queues[domain].current():
        _waited.set(_waited.get() + time.monotonic() - queued_at)
        yield


async def wait_for_slot(url: str, requests_per_second: float) -> None:
    """Return when a request to ``url`` may start. Call it immediately before sending.

    Args:
        url: The URL about to be requested. A host outside the paced domains returns at once.
        requests_per_second: This request's ceiling. ``0`` means no ceiling.
    """
    domain = _paced_domain(url, requests_per_second)
    if domain is None:
        return
    with _clock_lock:
        now = time.monotonic()
        start = max(now, _next_slot.get(domain, now))
        _next_slot[domain] = start + 1.0 / requests_per_second
    if start > now:
        _waited.set(_waited.get() + start - now)
        await asyncio.sleep(start - now)

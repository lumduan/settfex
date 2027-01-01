"""
Session manager for persistent curl_cffi sessions with automatic cookie handling.

This module provides a singleton session that mimics real browser behavior by:
1. Storing cookies automatically across requests (in memory + disk cache)
2. Making initial "warm-up" requests to get Incapsula cookies
3. Reusing the same session for all API calls
4. Caching cookies to disk for fast reuse across program restarts

Key features:
- **Fast Path**: Reuse cached cookies from disk (no warmup needed)
- **Kept until refused** (2.2.0): an accepted session has no age limit; a 403/452 replaces it
- **Paced** (2.2.0): at most 2 requests a second to each site, see ``FetcherConfig``
- **Challenge-aware** (2.1.0): Incapsula's challenge page is not a warm-up; it is never cached
- **Persistent**: Survives program restarts
- **Thread-Safe**: Safe for concurrent access
"""

import asyncio
import time
from http.cookiejar import Cookie
from pathlib import Path
from typing import Any, ClassVar
from urllib.parse import urlsplit

from curl_cffi import requests
from loguru import logger

from settfex.utils import _pacing
from settfex.utils.parsing import looks_like_incapsula_page
from settfex.utils.session_cache import SessionCache, get_global_cache

#: After a warm-up that drew a challenge, wait this long before warming up again. Without it a
#: caller looping over symbols would revisit the homepage before every one of them.
_CHALLENGE_REWARM_SECONDS = 60.0

#: A warm-up that failed without a challenge (an HTTP 503, say) never produced an accepted session,
#: so it is tried again after this long instead of being kept.
_FAILED_WARMUP_RETRY_SECONDS = 3600

#: The disk store needs a finite lifetime. "Until SET refuses it" is written as a year.
_KEPT_ROW_SECONDS = 365 * 24 * 3600

# Warmup site -> (homepage to visit for cookies, human label for logs).
#
# Incapsula cookies are PER-DOMAIN: a session warmed on one host is useless on another
# (live-probed 2026-08-16 — a set.or.th-warmed session gets HTTP 403 on www.settrade.com), which
# is why each host gets its own SessionManager instance and its own disk-cache entry. The homepage
# does not need to be section- or symbol-specific: one warmed session serves every URL on it.
WARMUP_URLS: dict[str, tuple[str, str]] = {
    "set": ("https://www.set.or.th/en/home", "SET"),
    "tfex": ("https://www.tfex.co.th/en/home", "TFEX"),
    "settrade": ("https://www.settrade.com/th/home", "Settrade"),
}

# Registrable domain -> warmup site, for get_session_for_url(). A URL is matched on its HOSTNAME:
# the host equals the domain or ends with "." + domain. Until 0.26.3 this was a substring test on
# the whole URL, so "https://evil.example/?next=www.settrade.com" routed to the Settrade session.
# Anything unmatched uses the SET warmup. Order is irrelevant (no host matches two entries).
_URL_WARMUP_SITES: tuple[tuple[str, str], ...] = (
    ("tfex.co.th", "tfex"),
    ("settrade.com", "settrade"),
)


def _is_incapsula_page(response: Any) -> bool:
    """Is this answer Incapsula's challenge page rather than the site's own?"""
    content = response.content
    return isinstance(content, bytes) and looks_like_incapsula_page(content)


def _site_cookie_domain(warmup_site: str) -> str:
    """The domain a site's cookies must belong to: its warmup host minus a leading ``www.``."""
    warmup_url, _ = WARMUP_URLS.get(warmup_site, WARMUP_URLS["set"])
    host = urlsplit(warmup_url).hostname or ""
    return host.removeprefix("www.")


def _cookie_to_cache(cookie: Cookie) -> dict[str, Any]:
    """The attributes that decide WHERE a cookie is sent, so a restore sends it nowhere else."""
    return {
        "name": cookie.name,
        "value": cookie.value,
        "domain": cookie.domain,
        "domain_specified": cookie.domain_specified,
        "path": cookie.path,
        "secure": cookie.secure,
        "expires": cookie.expires,
    }


def _cookie_from_cache(entry: Any, site_domain: str) -> Cookie | None:
    """Rebuild one cached cookie, or ``None`` if the entry is malformed or off-site.

    A cookie without a domain must never be restored: curl_cffi binds a domain-less cookie to
    the host of the FIRST request that carries it (``Cookies.get_cookies_for_curl``), wherever
    that request goes. A domain outside the site's own is refused as well, so a cache entry
    cannot direct a site's cookies to another host.
    """
    if not isinstance(entry, dict):
        return None
    name, value, domain = entry.get("name"), entry.get("value"), entry.get("domain")
    path = entry.get("path") or "/"
    expires = entry.get("expires")
    if not (isinstance(name, str) and name and isinstance(value, str)):
        return None
    if not (isinstance(domain, str) and domain and _pacing.host_in_domain(domain, site_domain)):
        return None
    if not isinstance(path, str) or (expires is not None and not isinstance(expires, int)):
        return None
    domain_specified = bool(entry.get("domain_specified"))
    return Cookie(
        version=0,
        name=name,
        value=value,
        port=None,
        port_specified=False,
        domain=domain,
        domain_specified=domain_specified,
        domain_initial_dot=domain.startswith("."),
        path=path,
        path_specified=True,
        secure=bool(entry.get("secure")),
        expires=expires,
        discard=expires is None,
        comment=None,
        comment_url=None,
        rest={},
    )


class SessionManager:
    """
    Singleton session manager for curl_cffi with automatic cookie persistence and caching.

    This class maintains a single curl_cffi session that automatically stores
    and reuses cookies, just like a real browser. Cookies are cached to disk
    for fast reuse across program restarts.

    Architecture:
        1. **Check Cache**: Look for the cookies of the last accepted session (FAST PATH)
        2. **Use Cached**: If found, create session with cached cookies, whatever their age
        3. **Warm Up**: If there are none, or the site refused them, visit the homepage
        4. **Update Cache**: Store new cookies for next time

    A session the site has accepted is kept until the site refuses it (2.2.0). Until then it was
    replaced after an hour, which traded a working session for a new one the site may challenge.

    Performance:
        - First run: ~2-3 seconds (warmup needed)
        - Subsequent runs: ~100ms (use cached cookies)
        - After a refusal: ~2-3 seconds (re-warm and cache)

    Key features:
    - Disk-based cookie cache (survives restarts)
    - Kept until the site refuses it, then refreshed once
    - Fallback to warmup on cache miss or bot detection
    - Thread-safe singleton pattern
    - Configurable browser impersonation

    Example:
        >>> # First call: warms up + caches cookies (~2-3s)
        >>> manager = SessionManager.get_instance()
        >>> await manager.ensure_initialized()
        >>> response = await manager.get("https://www.set.or.th/api/...")
        >>>
        >>> # Next call (even after restart): uses cache (~100ms)
        >>> manager = SessionManager.get_instance()
        >>> await manager.ensure_initialized()  # Fast - uses cached cookies!
        >>> response = await manager.get("https://www.set.or.th/api/...")
    """

    _instances: ClassVar[dict[str, "SessionManager"]] = {}
    _lock: ClassVar[asyncio.Lock] = asyncio.Lock()

    def __init__(
        self,
        browser: str = "chrome120",
        cache_dir: str | Path | None = None,
        cache_ttl: int | None = None,
        enable_cache: bool = True,
        warmup_site: str = "set",
    ) -> None:
        """
        Initialize session manager.

        Args:
            browser: Browser to impersonate (default: chrome120)
            cache_dir: Directory for session cache (default: ~/.settfex/cache)
            cache_ttl: Replace a session after this many seconds even if it still works. Default
                None (2.2.0): keep it until the site refuses it. It was 3600 before.
            enable_cache: Enable disk caching (default: True)
            warmup_site: Site to warmup with - 'set', 'tfex' or 'settrade' (default: 'set').
                Unrecognized values fall back to the SET warmup.
        """
        self.browser = browser
        self.cache_dir = cache_dir
        self.cache_ttl = cache_ttl
        self.enable_cache = enable_cache
        self.warmup_site = warmup_site.lower()
        self._session: requests.Session[Any] | None = None
        self._initialized = False
        # Serializes ensure_initialized() so a concurrent cold-start stampede warms once.
        self._init_lock = _pacing.LoopLock()
        self._last_warmup_time = 0.0
        # True once the site answered a warm-up with its own homepage (or a cached session that
        # did was loaded). Only such a session is kept without an age limit.
        self._accepted = False
        # Counts finished warm-ups, so that several requests refused together lead to one visit.
        self._generation = 0
        # When the last warm-up drew Incapsula's challenge page (monotonic), else None.
        self._challenged_at: float | None = None
        self._cache: SessionCache | None = None
        # Not the "<site>_session_<browser>" key of settfex <= 2.1.0, on purpose. Those versions
        # delete a row older than an hour, and <= 2.0.1 may store a challenged session in it.
        # Sharing it would let an older settfex on the same machine throw away a kept session.
        self._cache_key = f"{warmup_site}_kept_session_{browser}"
        logger.info(
            f"SessionManager created with browser={browser}, warmup_site={warmup_site}, "
            f"cache={'enabled' if enable_cache else 'disabled'}"
        )

    @classmethod
    async def get_instance(
        cls, browser: str = "chrome120", warmup_site: str = "set"
    ) -> "SessionManager":
        """
        Get singleton instance of SessionManager.

        Creates a separate instance per site (SET / TFEX / Settrade) so each keeps its own
        cookie jar - Incapsula cookies are per-domain and are not interchangeable.

        Args:
            browser: Browser to impersonate (default: chrome120)
            warmup_site: Site to warmup with - 'set', 'tfex' or 'settrade' (default: 'set')

        Returns:
            SessionManager instance
        """
        instance_key = f"{warmup_site}_{browser}"
        async with cls._lock:
            if instance_key not in cls._instances:
                cls._instances[instance_key] = cls(browser=browser, warmup_site=warmup_site)
            return cls._instances[instance_key]

    @classmethod
    def reset_instance(cls, warmup_site: str | None = None) -> None:
        """
        Reset singleton instance (useful for testing).

        Args:
            warmup_site: Specific site to reset ('set', 'tfex' or 'settrade'), or None to
                reset all
        """
        if warmup_site:
            # Reset specific site. Match on "<site>_" and NOT on the bare site name: instance
            # keys are f"{warmup_site}_{browser}", and "settrade_chrome120".startswith("set")
            # is True - resetting SET would silently close the Settrade session as well.
            prefix = f"{warmup_site}_"
            for key in list(cls._instances.keys()):
                if key.startswith(prefix):
                    instance = cls._instances[key]
                    if instance._session:
                        instance._session.close()
                    del cls._instances[key]
            logger.debug(f"SessionManager instance for {warmup_site} reset")
        else:
            # Reset all instances
            for instance in cls._instances.values():
                if instance._session:
                    instance._session.close()
            cls._instances.clear()
            logger.debug("All SessionManager instances reset")

    @property
    def _row_seconds(self) -> int:
        """How long a cached row may live: ``cache_ttl``, or a year when there is no age limit."""
        return _KEPT_ROW_SECONDS if self.cache_ttl is None else self.cache_ttl

    def _is_too_old(self, now: float) -> bool:
        """Must the session be replaced because of its age alone?"""
        if self.cache_ttl is not None:
            limit = self.cache_ttl
        elif self._accepted:
            return False
        else:
            limit = _FAILED_WARMUP_RETRY_SECONDS
        return now - self._last_warmup_time > limit

    async def _get_cache(self) -> SessionCache:
        """Get or create cache instance."""
        if self._cache is None:
            self._cache = await get_global_cache(
                cache_dir=self.cache_dir, default_ttl=self._row_seconds
            )
        return self._cache

    async def _try_load_from_cache(self) -> bool:
        """
        Try to load session from cache.

        Returns:
            True if loaded from cache, False if cache miss
        """
        if not self.enable_cache:
            return False

        try:
            cache = await self._get_cache()
            cached = cache.get(self._cache_key)

            if cached is None:
                logger.debug("Cache miss - no cached session found")
                return False

            # Check if expired
            if cache.is_expired(self._cache_key, max_age=self._row_seconds):
                logger.debug("Cache expired - will re-warm")
                cache.delete(self._cache_key)
                return False

            browser = cached.get("browser", self.browser)

            # Restore cookies WITH the domain/path/flags they were issued for (0.26.3). An entry
            # written by 0.26.2 or older holds only name -> value, and restoring that would bind
            # the cookies to whatever host the first request goes to, so it is a cache miss:
            # one anonymous warm-up, then the entry is rewritten in this format.
            entries = cached.get("cookie_jar")
            if not isinstance(entries, list) or not entries:
                if cached.get("cookies"):
                    logger.info(
                        "Cached session predates cookie domains (settfex <= 0.26.2) - "
                        "re-warming once instead of restoring cookies without a domain"
                    )
                else:
                    logger.warning("Cached session has no cookies")
                return False

            site_domain = _site_cookie_domain(self.warmup_site)
            cookies = [_cookie_from_cache(entry, site_domain) for entry in entries]
            if any(cookie is None for cookie in cookies):
                logger.warning(
                    f"Cached session has a malformed or off-site cookie (site domain "
                    f"{site_domain}) - re-warming instead of restoring it"
                )
                return False

            # Create new session with cached cookies
            if self._session is None:
                self._session = requests.Session()

            for cookie in cookies:
                assert cookie is not None  # narrowed by the any() check above
                self._session.cookies.jar.set_cookie(cookie)

            cookie_count = len(cookies)
            age = time.time() - cached.get("cached_at", 0)
            logger.success(
                f"✓ Loaded session from cache: {cookie_count} cookies "
                f"(age={age:.0f}s, browser={browser})"
            )

            self._initialized = True
            self._accepted = True
            self._last_warmup_time = cached.get("warmup_time", time.time())
            return True

        except Exception as e:
            logger.error(f"Failed to load from cache: {e}")
            return False

    async def _save_to_cache(self) -> None:
        """Save current session to cache."""
        if not self.enable_cache or self._session is None:
            return

        try:
            cache = await self._get_cache()

            # Extract cookies from session
            # curl_cffi cookies can be a dict-like object or Cookie objects
            cookies_dict = {}

            if hasattr(self._session.cookies, "items"):
                # If it's a dict-like object
                for name, value in self._session.cookies.items():
                    cookies_dict[name] = value
            else:
                # If it's an iterable of Cookie objects
                for cookie in self._session.cookies:
                    if hasattr(cookie, "name") and hasattr(cookie, "value"):
                        cookies_dict[cookie.name] = cookie.value
                    else:
                        # If it's already a dict or something else, skip
                        logger.warning(f"Unknown cookie format: {type(cookie)}")
                        continue

            if not cookies_dict:
                logger.warning("No cookies to cache")
                return

            # The full attributes, so a restore sends each cookie only where it was issued for.
            # "cookies" (name -> value) stays alongside for settfex 0.26.1/0.26.2 processes
            # reading the same cache directory.
            cookie_jar = [_cookie_to_cache(cookie) for cookie in self._session.cookies.jar]

            # Save to cache
            cache.set(
                self._cache_key,
                {
                    "cookie_jar": cookie_jar,
                    "cookies": cookies_dict,
                    "browser": self.browser,
                    "warmup_time": self._last_warmup_time,
                    "cookie_count": len(cookies_dict),
                },
                ttl=self._row_seconds,
            )

        except Exception as e:
            logger.error(f"Failed to save to cache: {e}")
            logger.debug(f"Cookie type: {type(self._session.cookies) if self._session else 'None'}")

    def _recently_challenged(self) -> bool:
        """Did a warm-up draw a challenge less than ``_CHALLENGE_REWARM_SECONDS`` ago?"""
        return (
            self._challenged_at is not None
            and time.monotonic() - self._challenged_at < _CHALLENGE_REWARM_SECONDS
        )

    async def ensure_initialized(self, force_warmup: bool = False) -> None:
        """
        Ensure session is initialized and warmed up.

        This method follows a two-path strategy:
        1. **Fast Path**: Try to load from cache (if enabled)
        2. **Slow Path**: Warm up by visiting SET homepage, then cache

        Initialization is serialized with a per-instance lock so a concurrent
        cold-start stampede warms up at most once instead of firing N duplicate
        warmup round-trips (which also risks tripping bot detection).

        A warm-up answered with Incapsula's challenge page (2.1.0) is logged, not cached, and not
        repeated for a minute, forced or not: asking again at once only deepens a refusal.

        Args:
            force_warmup: Force a new warm-up even if cache available
        """
        async with self._init_lock.current():
            await self._initialize_locked(force_warmup=force_warmup)

    async def _initialize_locked(self, force_warmup: bool = False) -> None:
        """Run the cache-load / warm-up sequence once. Caller must hold ``self._init_lock``."""
        # Fast path: Try cache first (unless forcing warmup)
        if not force_warmup and not self._initialized and await self._try_load_from_cache():
            logger.debug("Using cached session (fast path)")
            return

        if self._recently_challenged():
            logger.debug("The last warm-up drew a challenge less than a minute ago; not repeating")
            return

        # Check if warmup needed
        now = time.time()
        needs_warmup = (
            force_warmup
            or not self._initialized
            or self._challenged_at is not None
            or self._is_too_old(now)
        )

        if not needs_warmup:
            return

        # Slow path: Warm up session
        # Determine warmup URL based on site (unknown sites fall back to SET, as before)
        warmup_url, site_name = WARMUP_URLS.get(self.warmup_site, WARMUP_URLS["set"])

        logger.info(f"Warming up session with {site_name} homepage visit...")

        try:
            # Create session if needed
            if self._session is None:
                self._session = requests.Session()
                logger.debug("Created new curl_cffi Session")

            # Warm-up: Visit homepage to get Incapsula cookies
            headers = {
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/140.0.0.0 Safari/537.36"
                ),
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate, br",
                "DNT": "1",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-User": "?1",
                "Cache-Control": "max-age=0",
            }

            # Run in thread since curl_cffi Session is sync
            def do_warmup() -> Any:
                assert self._session is not None
                response = self._session.get(
                    warmup_url,
                    headers=headers,
                    impersonate=self.browser,
                    timeout=30,
                )
                return response

            # The homepage visit is a request like any other, so it takes a slot too.
            await _pacing.wait_for_slot(warmup_url, _pacing.DEFAULT_REQUESTS_PER_SECOND)
            response: Any = await asyncio.to_thread(do_warmup)

            if _is_incapsula_page(response):
                # It sets cookies and can arrive under HTTP 200, so until 2.1.0 it was logged as
                # a success and cached for an hour. The request still goes out once: an endpoint
                # may answer without these cookies, and a refusal is reported by the fetcher.
                logger.warning(
                    f"{site_name} answered the warm-up with a bot-protection challenge "
                    f"(HTTP {response.status_code}), not its homepage. The session is not cached; "
                    f"requests will probably be refused."
                )
                self._initialized = True
                self._accepted = False
                self._challenged_at = time.monotonic()
                return

            self._challenged_at = None
            self._accepted = response.status_code == 200
            if self._accepted:
                # Check if we got cookies
                cookie_count = len(response.cookies)
                logger.success(f"✓ Session warmed up successfully (got {cookie_count} cookies)")
                self._initialized = True
                self._last_warmup_time = now

                # Save to cache for next time
                await self._save_to_cache()
            else:
                logger.warning(f"Warmup request returned {response.status_code}, continuing anyway")
                self._initialized = True
                self._last_warmup_time = now

        except Exception as e:
            logger.error(f"Failed to warm up session: {e}")
            # Don't fail - continue with unwarmed session
            self._initialized = True
        finally:
            self._generation += 1

    async def _replace_refused_session(self, sent_with: int) -> None:
        """Drop the session the site just refused and warm up once.

        Nothing happens when a warm-up has finished since the refused request was sent: another
        request was refused too and already replaced the session. Without that check, every worker
        of a batch would throw away the session the one before it had just opened.

        Args:
            sent_with: ``self._generation`` when the refused request was sent.
        """
        async with self._init_lock.current():
            if self._generation != sent_with:
                return
            self._accepted = False
            if self.enable_cache:
                cache = await self._get_cache()
                cache.delete(self._cache_key)
            await self._initialize_locked(force_warmup=True)

    async def get(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        timeout: int = 30,
        auto_retry_on_bot_detection: bool = True,
        requests_per_second: float = _pacing.DEFAULT_REQUESTS_PER_SECOND,
    ) -> Any:
        """
        Make GET request using persistent session.

        If request fails with bot detection (HTTP 403/452), automatically
        re-warms the session and retries once. Since 2.1.0 there is no retry when the warm-up
        itself drew a challenge: a cold session that is refused costs 2 requests, not 4.

        Args:
            url: URL to fetch
            headers: Optional headers to include
            timeout: Request timeout in seconds
            auto_retry_on_bot_detection: Auto re-warm and retry on bot detection
            requests_per_second: The ceiling this request waits for (2.2.0), shared with every
                other request to the same site in this process. 0 means no ceiling.

        Returns:
            Response object from curl_cffi

        Raises:
            Exception: If session not initialized or request fails after retry
        """
        # The session is checked at the front of the queue, not when the call was made: one the site
        # has refused in the meantime is replaced before this request is sent with it.
        async with _pacing.turn(url, requests_per_second):
            await self.ensure_initialized()
            await _pacing.wait_for_slot(url, requests_per_second)

        if self._session is None:
            raise RuntimeError("Session not initialized")

        logger.debug(f"GET {url} (using persistent session with cookies)")

        def do_request() -> Any:
            assert self._session is not None
            return self._session.get(
                url,
                headers=headers or {},
                impersonate=self.browser,
                timeout=timeout,
            )

        sent_with = self._generation
        response: Any = await asyncio.to_thread(do_request)
        logger.debug(
            f"Response: {response.status_code}, cookies in session: {len(self._session.cookies)}"
        )

        # Check for bot detection and auto-retry. A stale cookie also ends in a 403, so re-warming
        # stays worth one try, unless the homepage itself is being challenged.
        if (
            auto_retry_on_bot_detection
            and response.status_code in [403, 452]
            and not self._recently_challenged()
        ):
            logger.warning(
                f"Bot detection detected (HTTP {response.status_code}), "
                "re-warming session and retrying..."
            )

            await self._replace_refused_session(sent_with)
            if self._recently_challenged():
                return response  # The refusal stands; the fetcher reports it.

            # Retry once, ahead of the queue
            await _pacing.wait_for_slot(url, requests_per_second)
            response = await asyncio.to_thread(do_request)
            logger.debug(f"Retry response: {response.status_code}")

        return response

    def close(self) -> None:
        """Close the session."""
        if self._session:
            self._session.close()
            self._session = None
            self._initialized = False
            logger.debug("Session closed")


# Convenience functions for quick access
async def get_shared_session(
    browser: str = "chrome120", warmup_site: str = "set"
) -> SessionManager:
    """
    Get the shared SessionManager instance.

    This is the recommended way to get a session with automatic cookie handling.

    Args:
        browser: Browser to impersonate (default: chrome120)
        warmup_site: Site to warmup with - 'set', 'tfex' or 'settrade' (default: 'set')

    Returns:
        Initialized SessionManager instance

    Example:
        >>> # For SET APIs
        >>> session = await get_shared_session(warmup_site="set")
        >>> response = await session.get("https://www.set.or.th/api/...")
        >>>
        >>> # For TFEX APIs
        >>> session = await get_shared_session(warmup_site="tfex")
        >>> response = await session.get("https://www.tfex.co.th/api/...")
        >>>
        >>> # For Settrade APIs (analyst consensus)
        >>> session = await get_shared_session(warmup_site="settrade")
        >>> response = await session.get("https://www.settrade.com/api/set-fund/...")
    """
    manager = await SessionManager.get_instance(browser=browser, warmup_site=warmup_site)
    await manager.ensure_initialized()
    return manager


async def get_session_for_url(url: str, browser: str = "chrome120") -> SessionManager:
    """
    Get SessionManager instance appropriate for the given URL.

    Automatically detects the warmup site (SET / TFEX / Settrade) from the URL's host. A
    settrade.com URL must never fall through to the SET warmup: Incapsula cookies are
    per-domain, and set.or.th cookies are rejected with HTTP 403 on www.settrade.com.

    Args:
        url: URL to fetch (e.g., "https://www.set.or.th/api/...", "https://www.tfex.co.th/api/..."
            or "https://www.settrade.com/api/set-fund/...")
        browser: Browser to impersonate (default: chrome120)

    Returns:
        Initialized SessionManager instance

    Example:
        >>> session = await get_session_for_url("https://www.set.or.th/api/...")
        >>> # Automatically uses SET warmup
        >>>
        >>> session = await get_session_for_url("https://www.tfex.co.th/api/...")
        >>> # Automatically uses TFEX warmup
        >>>
        >>> session = await get_session_for_url("https://www.settrade.com/api/set-fund/...")
        >>> # Automatically uses Settrade warmup
    """
    # Auto-detect the warmup site from the URL's HOSTNAME; anything unmatched uses the SET warmup.
    host = urlsplit(url).hostname or ""
    warmup_site = next(
        (site for domain, site in _URL_WARMUP_SITES if _pacing.host_in_domain(host, domain)), "set"
    )

    return await get_shared_session(browser=browser, warmup_site=warmup_site)

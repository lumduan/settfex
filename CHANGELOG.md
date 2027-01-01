# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## Upgrading from 0.3.x, 0.15.x or 0.17.x

The 0.3, 0.15 and 0.17 lines received one last security release each (0.3.1, 0.15.1, 0.17.1, on
2026-11-02, removing `diskcache`). They get no further fixes: the way forward is the latest release.
This section collects everything between those lines and the latest one that can change what your
code sees, so you do not have to read every release below. Most code needs no change at all.

**Verified 2026-11-03 against four downstream consumers** (TFEX trading statistics, underlying
price and series list; ThaiBMA yield curve; corporate actions; stock list; holidays). Each one's own
test suite passed unchanged on 0.26.3, and live calls through its own code returned the same fields
with the same types as on its pinned line. Concretely: the four suites (190, 1,899, 233 and 1,334 tests) passed
on both versions, and a live comparison after the TFEX day close (16:57-16:59 ICT) produced
identical output on both versions for every path: TFEX settlement and underlying price (S50X26),
the series list (762 series), trading statistics, corporate actions (CPALL), the ThaiBMA carry
rate, the stock list (3,605 SET rows) and the holiday calendar (20 holidays).

### 1. Change the pin

- Lift any upper cap (e.g. `<0.18`), then `uv lock --upgrade-package settfex==<latest>`. Pin the
  exact version: an open range would also take any later minor release unseen.
- `requires-python` is still `>=3.11`, and the runtime floors are unchanged (`curl-cffi>=0.6.0`,
  `pydantic>=2.0.0`, `loguru>=0.7.0`). `diskcache` is no longer a dependency at all.

### 2. What changes for everyone (no code change needed, but expect it)

- **One extra warm-up per site on the first run.** The session cache is a new store (0.26.1:
  sqlite3 + JSON, nothing is unpickled), and since 0.26.3 cookies are cached with the domain they
  were issued for. Older entries are treated as a miss, never guessed. The old
  `~/.settfex/cache/cache.db` is never opened again; delete it if you like.
- **settfex is silent by default (0.24.2), and no longer removes your loguru handlers at import.**
  Errors are still raised; only settfex's own log lines are off. To see them, call
  `logger.enable("settfex")` after `import settfex`, or `setup_logger()`.
  `setup_logger()` no longer prints frame locals in logged tracebacks (0.26.2).
- **Exceptions are typed (0.9.0) and only ever got wider.** Every settfex error is still an
  `Exception`, so `except Exception` behaves as before. `ResponseParseError` is now also a
  `FetchError` (0.24.0) and still a `ValueError`; `SymbolNotFoundError` is now also a
  `NotFoundError` (0.25.0). If you retry on `FetchError`, catch `NotFoundError` first, and catch
  `BlockedError` (a WAF block page, never worth retrying) before `ValueError`. Import exceptions
  from `settfex.exceptions`. An unknown TFEX series raises `SeriesNotFoundError` from 0.27.0
  (still an `HTTPStatusError`, now also a `NotFoundError`).
- **At most 2 requests a second to each of SET, TFEX and Settrade (2.2.0).** Loops over many symbols
  take longer, so check timeouts of your own around them. `FetcherConfig(requests_per_second=...)`
  changes it.
- **New keyword parameters were appended, with defaults**, e.g. `get_stock_list(include_indices=...)`
  and `setup_logger(filter=...)`. No parameter was renamed or reordered on these lines' functions.

### 3. Only if you use these

- **`get_stock_list()`** (from 0.3.x only): since 0.8.0 each stock is enriched with its index
  membership by default, which costs extra requests. `include_indices=False` gives the 0.3 behaviour.
- **`get_holidays()`**: a 401 is no longer retried (0.24.1), so it fails in seconds rather than
  minutes. The endpoint answers 401 for the current year **intermittently**, on every version
  (#140): reported as persistent from 2026-09-20, yet a 30-minute poller succeeded at least once
  on every logged day. Retry later, and keep a fallback.
- **Company profile** (from 0.3.x only): `Management.start_date` can be `None` (0.10.1). Guard
  before `.strftime()`.
- **`to_dataframe()`** with pandas 3 (0.19.0): missing values are `NaN`, not `None`. Use
  `pd.isna()`.
- **`Stock.get_latest_price()`**: on the latest release it returns SET's traded price for every
  symbol, as it did on 0.15.x.
  - From 0.16.0 to 1.0.1, DR symbols returned a third-party indicative price instead.
  - 2.0.0 removed that service (see 2.0.0 below), so code written for 0.15.x behaves the same.
  - Do not pass `prefer_dr_indicative`: it is ignored and warns.
- **SEC documents** (`settfex.services.sec`): read the **Migration** list under 0.24.0 below.
  `SecDocumentList` and `DownloadResult` are Pydantic models (`isinstance(x, list)` is now
  `False`); name lookups need `allow_name_match=True`; the incidental re-export
  `settfex.services.sec.sec.SymbolNotFoundError` is gone (`CompanyNotFoundError` from
  `settfex.exceptions`).
- **Analyst consensus**: an unknown symbol raises `SymbolNotFoundError` (0.25.0 per-symbol table,
  0.26.0 overall summary).
- **Building response models by hand**: `IndexListResponse.indices` and
  `IndexInfoListResponse.index_industry_sectors` became required (0.24.0); an empty list is fine.

### 4. Check it

Run your own test suite on the new pin, then make one live call through each settfex function you
use and compare the fields you read. That is how the verification above was done.

## [Unreleased]

## [2.2.0] - 2027-01-01

Two changes that make settfex a lighter and steadier visitor to SET, TFEX and Settrade. **Your code
does not have to change, but loops over many symbols take longer.** Read the first entry if you have
your own timeouts.

### Changed
- **At most 2 requests a second to each of SET, TFEX and Settrade, by default.** Until now nothing
  limited it. The ceiling is shared by everything in one process: every service, fetcher, thread and
  event loop. Warm-ups and retries count. SEC, the Bank of Thailand, the earnings-call API and
  YouTube are not affected, and two processes do not know about each other.
  - **What takes longer:** 100 symbols with one request each take about 50 seconds, and 900 take
    about 7.5 minutes, however many run at once. `get_stock_list()` sends about a dozen requests to
    add index membership, so it takes about 6 seconds; `include_indices=False` sends one. A single
    call is as fast as before.
  - **Check your own timeouts.** A request waiting its turn is not covered by
    `FetcherConfig.timeout`, which still starts when it is sent. `asyncio.wait_for(...)` around a
    call, or an HTTP client waiting for a server that uses settfex, does count the wait.
  - **To change it:** `FetcherConfig(requests_per_second=5)`; `0` removes the ceiling.
  - This is about being a light visitor. No link between settfex's speed and a refusal was found.
- **A session the site has accepted is kept until the site refuses it.** Until now it was replaced
  after an hour, even when it still worked, by a new one that the site could challenge. Measured on
  SET on 2027-01-01: one session kept for 4 hours was accepted 8 times out of 8, while 10 of 13 new
  ones opened in between were challenged.
  - `SessionManager(cache_ttl=...)` still sets an age limit if you want one. Its default is now
    `None` instead of `3600`.
  - A warm-up that failed for another reason (an HTTP 503, no connection) is tried again as before.
  - The first run after upgrading warms up once per site. Sessions are stored under a new key,
    because an older settfex on the same machine deletes its entry after an hour.

### Added
- `FetcherConfig.requests_per_second` and `SessionManager.get(requests_per_second=...)`.

### Fixed
- **Requests refused together now cause one homepage visit, not one each.** Six workers refused at
  the same moment used to make 6 visits, each throwing away the session the one before it had just
  opened. Requests still in the queue wait for the new session instead of going out with the
  refused one.
- **Concurrent calls in a second `asyncio.run()` no longer raise `RuntimeError: ... is bound to a
  different event loop`** when the session has to be warmed up in both.

## [2.1.0] - 2026-12-31

### Changed
- **A session refused by SET, TFEX or Settrade now raises `BlockedStatusError`, not a bare
  "HTTP 403".** It is raised for a 403 or 452 that carries Incapsula's page. **Stop and back off
  when you catch it.** settfex recognises the page and never solves it.
  - Handlers written before still catch it: it is an `HTTPStatusError`, a `FetchError` and a
    `BlockedError`, with the same `status_code`.
  - Like every `BlockedError` it is also a `ValueError`: catch it before `ValueError` if you treat
    that as bad input.
  - Its `symbol` is `None` (the SET stock services used to fill it in); `url` names the request.
  - `get_holidays()` no longer retries a 403 that carries the page.
- **settfex is no longer published to PyPI** (2026-12-04, the maintainer's decision). A release is
  now a GitHub Release (sdist + wheel) started by a `vX.Y.Z` tag. The workflow's PyPI publish job
  and the break-glass `twine` path are removed. The releases already on PyPI (up to 2.0.1) are
  not changed by this. Install a release from the repository by tag, e.g.
  `settfex @ git+ssh://git@github.com/lumduan/settfex.git@v2.1.0`.
- Only repository admins can create, move or delete `v*` tags (a repository ruleset), because a
  tag starts a release and consumers pin tags.

### Added
- `BlockedStatusError` and `looks_like_incapsula_page()` in `settfex.utils.parsing`.
- `ExecutiveTrade.public_remark` (and the raw key `public_remark`): the text of the
  `หมายเหตุการเผยแพร่` / `Public Remark` column the SEC added to the Form 59 listing. `None` when
  empty, which it was on every row checked.

### Fixed
- **A bot-protection challenge was taken for a successful session warm-up.** On 2026-12-31 SET's
  homepage answered some sessions with a 212-byte Incapsula challenge under HTTP 200. settfex
  logged "Session warmed up successfully", cached that session for an hour, and spent 4 requests
  on each refused call.
  - The challenge is now recognised and logged as a warning, and the session is not cached.
  - A cold call that is refused costs 2 requests: the homepage and the request itself, which still
    goes out because some endpoints answer without the cookies.
  - The homepage is asked again at most once a minute while it is being challenged.
  - A stale cached session still gets its one re-warm and retry.
  - The same page under HTTP 200 on a data request raises `BotChallengeError`; it used to be a JSON
    parse error.
- **Form 59 (`get_executive_trades`) raised `ParseError` on every query** after the SEC changed the
  listing page, some time between 2026-10-07 and 2026-12-29. No wrong data was returned: the layout
  check refused the page. Both layouts are now read. Reported, with a first patch, in PR #236 by
  tonezzz.
  - The page has a tenth column, and the ninth was renamed. `remark` keeps its meaning.
  - `price` now carries 3 decimals on rows that link a report (`8.733` for a filed `8.7333`), 2 on
    older ones. Details are matched at the precision the page shows.
  - A company merged away can have an empty symbol: old GULF Energy rows now read `บมจ.()`.
    `symbol` is `""` for them, and `company_name` still names the company. Before, one such row
    failed the whole query.
- **Bank of Thailand: a transient gateway failure is retried.** BOT's gateway sometimes answers
  HTTP 400 with `{"moreInformation": [{"message": "technical error"}]}`.
  - Live 2026-12-09: the same Statistics `/observations` request went 400, 400, then 200 within a
    minute. A downstream consumer's boot had hit it and fallen back to a cached rate.
  - `BotClient.get` now retries exactly that answer up to `FetcherConfig.max_retries` times, the
    delay doubling from `retry_delay`. Any other 400 still raises at once.
  - A persistent one raises the same `HTTPStatusError` (status 400) as before, so no handler
    changes. Only the latency changes.

## [2.0.1] - 2026-12-02

### Fixed

- **`get_chart_quotation(period="1Y")` (and the other daily periods) raised `ResponseParseError`.**
  SET answers those periods with `"intermissions": null`, and `ChartQuotation` required a list.
  `null` now reads as an empty list, exactly like a missing key always did, for `intermissions`
  and `quotations`. The field types are unchanged.
  - The raw `fetch_chart_quotation_raw()` was never affected.
  - Reported by a downstream session on 2026-12-02. Pinned with SET's live `1Y` payload for
    ADVANC, captured 15:03:35 ICT.
- Documented, not changed: on daily periods `change`/`percent_change` are measured against the
  window's `prior`, not day over day.

### Internal

- **Documentation: SET's stock chart endpoint rejects `period="3Y"`, `"5Y"` and `"MAX"`** (HTTP
  400, live 2026-12-02); `"1Y"` is the deepest history (daily close, volume, value). The docs,
  docstrings, AGENTS.md and CLAUDE.md said all nine periods worked. No code changed.

## [2.0.0] - 2026-12-02

**settfex 2.0: a Depositary Receipt's price comes from SET only.**
- The DR "indicative price" service is removed, at the data owner's request. It priced DRs from
  a third-party chart scanner (TradingView).
- settfex no longer contacts TradingView in any way.
- SET itself publishes no DR fair-value number (its DR page links out for one), so a DR's price
  is now its own SET trade.
- This is a major release because public API is removed. There is no warning period: a removal at
  the data owner's request cannot wait for one, the same as the ThaiBMA removal in 1.0.0.

### Removed

- The module `settfex.services.set.stock.dr_indicative_price` and everything in it:
  `get_dr_indicative_price()`, `DrIndicativePriceService`, `DrIndicativePrice`,
  `DrIndicativeQuotation` and `TradingViewQuote`.
- `Stock.get_indicative_price()`, `Stock.get_tradingview_url()`, the
  `Stock.dr_indicative_price_service` property, and `DrProfile.tradingview_url`.
- The constants `TRADINGVIEW_SCANNER_BASE_URL`, `TRADINGVIEW_SCAN_ENDPOINT`,
  `TRADINGVIEW_ORIGIN` and `TRADINGVIEW_REFERER`.
- Incidental: `settfex.services.set.stock.stock` no longer has `SymbolNotFoundError` in its
  namespace. Import it from `settfex.exceptions`, as always documented.

### Changed

- `Stock.get_latest_price()` returns SET's own traded price for DRs, exactly as for any symbol: a
  plain `Quotation` with real volume.
  - Until now it returned a third-party fair value (`DrIndicativeQuotation`) for DRs by default.
  - It no longer probes the DR profile first, so a DR costs one request instead of up to two.
- `DrProfile` still carries SET's `indicative_price_symbol` and `indicative_price_url` verbatim.
  settfex never requests the link. `indicative_expression` still parses the formula, as data.

### Deprecated

- `Stock.get_latest_price(prefer_dr_indicative=...)` is accepted and ignored, and emits a
  `DeprecationWarning` (registry id `stock-latest-price-prefer-dr-indicative`). It goes in 3.0.0.
  Callers were advised on 2026-12-02 to pass `prefer_dr_indicative=False`, and removing the
  argument outright would have broken exactly them.

### Migration

| Before (≤ 1.0.1) | Since 2.0.0 |
|---|---|
| `await get_dr_indicative_price("GOOG80")` | No replacement: SET publishes no DR fair value. Price the DR from SET: `await Stock("GOOG80").get_latest_price()` |
| `await Stock(s).get_indicative_price()` | as above |
| `await Stock(s).get_tradingview_url()` | `(await Stock(s).get_dr_profile()).indicative_price_url` (SET's link, verbatim) |
| `profile.tradingview_url` | `profile.indicative_price_url` |
| `await dr.get_latest_price(prefer_dr_indicative=False)` | `await dr.get_latest_price()`: same result, drop the argument |
| `isinstance(q, DrIndicativeQuotation)` | always a plain `Quotation` |

### Internal

- **CI must pass before a merge, and runs locally first.**
  - **Required checks:** `main`'s ruleset now requires `Lint & Type`, `Test (py3.11)` through
    `Test (py3.15)` and `pre-commit (all files)`.
  - **No path filter:** `ci.yml` dropped it, because a filtered workflow that never starts would
    leave a required check pending forever.
  - **Pre-push hook:** `uv run pre-commit install` now installs one too. Before every
    `git push` it runs CI's command list (lock check, ruff, format, mypy, the suite with the
    coverage floor), about a minute on the development interpreter.
  - **Proved both ways:** it passes on a clean tree, and blocks a push with a deliberately
    failing test (exit code 1).
- **Repository settings:**
  - the PyPI environment accepts deployments only from `v*` tags;
  - GitHub Actions must be pinned to full commit SHAs, so an unpinned `uses:` fails to start;
  - CodeQL default setup (Python and Actions) is on. Its first analysis found 0 alerts.

## [1.0.1] - 2026-12-01

### Security

- **SEC downloads could write outside `dest_dir` (path traversal, CWE-22,
  [GHSA-5746-7xx4-rrhq](https://github.com/lumduan/settfex/security/advisories/GHSA-5746-7xx4-rrhq)).**
  Affects 0.13.0 through 1.0.0, every release with the SEC download service. **Upgrade to
  1.0.1.** The 0.15.x and 0.17.x maintenance lines get no backport. Fixed by `_safe_filename` in
  `sec/download.py`.
  - **The flaw:** the saved filename came verbatim from the server's `Content-Disposition`
    (URL-decoded), and `save()` joined it onto the destination directory.
  - **What escaped:** each of these wrote outside the chosen directory:
    - `../x` and the encoded `..%2Fx`;
    - IDISC's bare-header form;
    - an absolute path. `Path(dest) / "/abs"` discards `dest` altogether.
  - **Who could exploit it:** whoever controls the server's answer. `download()` accepts any
    absolute URL, so a URL handed to an agent was enough.
  - **Now:** every filename is reduced to one path component before it touches the filesystem:
    - the last segment after `/` or `\` survives;
    - control characters and `:` become `_`;
    - `""`, `.` and `..` give a fallback name.

    `DownloadedFile.save()` re-applies the same rule, for models built or loaded by hand. Thai
    and other non-ASCII filenames are unchanged.
  - **How it was found:** on a loopback server against 1.0.0, 2026-11-30.
  - **Tests:** 13 regression tests fail on 1.0.0 and pass now.

### Fixed

- **`download_all(dest_dir=...)` into a directory that did not exist yet lost every file but
  the last.**
  - **The cause:** `save()` reads a path that does not exist (and has no trailing slash) as a
    FILE path.
  - **The effect:** the whole batch was written to one file named after the directory, each
    item overwriting the previous one. `is_complete` was still `True`.
  - **Now:** a batch's `dest_dir` is created as a directory first. This also covers
    `SecCompany.download_all` and `download_sec_documents`.
  - **Not changed:** single-file `download_sec_document(dest_dir=...)` /
    `SecCompany.download(dest_dir=...)` keep `save()`'s file-or-directory rule.

### Changed

- **Python 3.14 and 3.15 are supported and tested.** This is listed under Changed, not
  Added: it widens the declared support without adding any API, so this release is a patch. Both are now in the CI matrix and in the
  package classifiers.
  - Nothing in settfex needed to change: on 3.14.10 and 3.15.2 every unit test passes.
  - Every compiled runtime dependency (pydantic-core, curl_cffi, cffi) already ships cp314 and
    cp315 wheels.
  - The one fix was in the test harness: the API-surface golden now renders `Optional[X]` the
    way 3.14+ prints it, as `X | None`, on every version.

### Internal

These change no runtime code and no dependency floor.

- **The test-coverage floor rises from 85% to 90%** (`--cov-fail-under`). The suite measures
  92.71% (92.63% on Python 3.14+). The floor exists to sit just below the level actually
  reached, and 85% had drifted 7.7 points under it.

- **The lock is resolved only for Python >= 3.11.5** (`[tool.uv] environments`).
  - **Why:** on 3.11.0-3.11.4 the lock forked, and soupsieve (examples extra only) fell back to
    2.10, inside three advisories (GHSA-mmhr-3c5m-f64f, GHSA-6655-6qjp-jx7x and
    GHSA-7g44-g9rc-x53w). No fixed soupsieve supports those interpreters.
  - **What changed:** the lock diff is that one removed entry. `requires-python` stays
    `>=3.11`, so users are unaffected. A contributor on 3.11.0-3.11.4 can no longer `uv sync`.

- **Full lock refresh: every package in `uv.lock` is now at its latest release.** That is 86
  packages, one commit each.
  - **Why:** until now Dependabot only ever bumped direct dependencies, so 89 transitive entries
    had drifted behind what a fresh `pip install` gives users. CI was testing an older
    environment than the one users run.
  - **Method:** each commit's lock diff was checked against that package's own dependency
    closure, and each commit passed the full gates.
  - **Bumps that reach users:** `certifi` 2026.10.23 → 2026.11.20 (the CA bundle curl_cffi
    trusts), `pycparser` 2.23 → 3.12, `annotated-types` 0.7.0 → 0.8.0 and `typing-inspection`
    0.4.4 → 0.4.5.
  - **Bumps in the extras:** under the `dataframe` extra, pandas 3.1.2, numpy 2.5.5 and
    `python-dateutil` 2.9.0.post0 → 4.0.0. dateutil's time-zone rewrite and stricter `isoparse`
    already reach anyone installing pandas today; now CI tests them. `tzdata` moves 2025.2 →
    2026.6.
  - **Verified:**
    - the full suite on 3.11-3.15;
    - pip-audit over every extra;
    - the `examples` extra imports;
    - a budgeted live probe with an empty cookie cache: 7/7 SET, TFEX and Bank of Thailand
      probes passed, so the new CA bundle accepted cold TLS handshakes.

- **CI now runs for documentation-only changes too.**
  - **The gap:** the test workflow triggered only on `.py`, `pyproject.toml`, `uv.lock` and
    `tests/**`. Yet tests read README.md (its links into `docs/` and `examples/` must resolve),
    AGENTS.md, CLAUDE.md and CHANGELOG.md, so a docs-only PR never ran the guards written for it.
  - **Now:** `**/*.md`, `docs/**` and `examples/**` trigger CI.

- **The CI uv pin 0.13.9 → 0.13.10**, in all nine `version:` inputs.
  - **Why:** 0.13.9 was inside uv's own advisory **GHSA-vjvj-3m3f-fgmm** (low, ZIP payload
    obfuscation), published 2026-11-24, the day 0.13.9 was pinned.
  - **Checked:** every CI uv command was replayed under 0.13.10 first:
    - `lock --check` (lock unchanged), both frozen syncs, ruff and mypy;
    - pytest: 1698 passed, 92.71%;
    - build with the `py.typed` check, bandit (6, unchanged) and pip-audit (clean).
  - **Now watched:** pip-audit never inspects the uv binary, so the monthly drift report now
    lists any published uv advisory whose range covers the pin. Tested against 0.13.9 (flags
    the low one), 0.13.10 (clean) and 0.12.17 (flags the high GHSA-hq85-5cpj-mr62 too, which
    the 11-24 bump had closed).

- **Workflow hardening.** Every GitHub Action is pinned to a commit SHA with its version as a
  comment, and checkouts no longer keep the token on disk.
  - **`release.yml` runs with least privilege:**
    - only the PyPI publish job can mint the OIDC token, and only the GitHub Release job can
      write to the repository;
    - the release jobs no longer restore a build cache;
    - tag-derived values reach shell through the environment.
  - **Explicit read-only tokens:** `ci.yml`, `pre-commit.yml` and `security.yml` now state
    `contents: read`.
  - **Result:** zizmor went from 62 findings (32 high) to 1 informational.
  - **actionlint found a long-standing bug:** the PyPI environment URL was always empty
    (`needs.validate` was not listed).
- **The build backend is pinned**: `hatchling==1.33.0`, the version that built 1.0.0. A local
  build gives the same 77 files.
  - The monthly drift report now flags the pin when it falls behind.
  - The report's standing note that it was "unconstrained" is corrected.

- **Lock refresh (PR #202, supersedes Dependabot #187, #188, #189 and #201):**
  - **Bumps** (one commit per package; each lock diff moved only that package and its closure):
    - loguru 0.7.3 → 0.8.0;
    - pydantic 2.14.3 → 2.14.4, with pydantic-core 2.50.4 → 2.50.5;
    - youtube-transcript-api 1.2.4 → 1.2.5;
    - pytest-asyncio 1.4.0 → 1.5.0.
  - **#188's floor raise was not taken.** It also raised the dev floor to `pytest-asyncio>=1.5.0`.
    The floor stays at `>=1.2.0`, because the policy raises a floor only for a proven
    incompatibility.
  - **loguru 0.8.0 changes its own defaults**, not settfex's formats:
    - its default format now shows the timezone offset;
    - it honours `NO_COLOR`/`FORCE_COLOR`, and `TERM=dumb` disables colour.
- **`astral-sh/setup-uv` v10.3.3 → v10.4.0** in all nine steps (Dependabot #200).
- **ruff 0.16.8 → 0.17.6:**
  - The two-place bump: `uv.lock` and the `.pre-commit-config.yaml` rev, moved in lockstep.
  - 0.17's changes to the default rule set and default target version do not apply, because
    settfex sets `select` and `target-version` itself.
  - Zero findings and zero reformats over the tree.
- **The CI uv pin 0.12.17 → 0.13.9**, in all nine `version:` inputs:
  - **How it was checked:** every uv command CI runs was replayed under 0.13.9 before the flip,
    in a scratch environment: `lock --check` (lock accepted unchanged), `sync --frozen` (dev, and
    dev + all extras), ruff, mypy, pytest (1698 passed, 92.71%), `python -m build` with the
    `py.typed` assertion, bandit and pip-audit.
  - **Why nothing breaks:** none of 0.13's breaking changes applies. Its default Python is now 3.15,
    but `.python-version` pins the interpreter, and CI uses no included constraints files.
- **CI now really tests 3.11 and 3.12.**
  - **The defect:** the matrix labelled py3.11/py3.12/py3.13 ran CPython 3.13.15 in all three
    jobs. `uv sync` follows `.python-version` (3.13), not the `uv python install` step before it.
    So the 3.11 floor in `requires-python` had never been tested in CI.
  - **The fix:** the test job sets `UV_PYTHON` from the matrix, and a new step fails the job when
    the interpreter differs from the matrix version.
  - **What actually running 3.11/3.12 found:** one test failed, the L1 golden. It was generated on
    3.13 and recorded two 3.13-only renderings:
    - 3.13 moved `Path` into the private `pathlib._local`;
    - a type alias reports a different `__module__` on each version, so the `Day`/`Number`/
      `Text`/`Flag` aliases counted as exports on 3.13 only.
  - **The snapshot is now version-stable:**
    - `pathlib._local.` is normalized to `pathlib.`;
    - aliases are recorded on every version.
  - **The golden diff is exactly those two changes:**
    - five annotations now read `pathlib.Path`;
    - `DayLike` (two modules) and `PeriodLike` were added;
    - nothing was removed.
  - **Result:** the full suite passes on 3.11.18, 3.12.16 and 3.13.11 (1698 passed, 92.71% each).

## [1.0.0] - 2026-11-23

**settfex 1.0: ThaiBMA out, Bank of Thailand in.**
- `www.thaibma.or.th` now forbids automated access (see 0.30.1), so its service is removed.
- In its place: the Bank of Thailand's official API, six products and 32 endpoints, with each user's
  own free tokens.
- From 1.0, breaking changes need a major version.

### Removed

- **`settfex.services.thaibma`**, entirely:
  - `ThaiBMA`, `get_government_yield_curve`, `get_yield_curve_history`, `get_bond_yield_history`
    and `get_yield_curve_availability`;
  - the `YieldCurve`, `YieldCurveHistory`, `YieldCurveAvailability`, `CurvePoint` and `BondQuote`
    models, and the top-level re-exports of all of these.
  - **Why:** since about 2026-11-21 the site answers every automated request with HTTP 403 and
    "Automated access is not permitted … please use the ThaiBMA API service at
    https://apiportal.thaibma.or.th". It cannot work again, and settfex does not work around a data
    owner's prohibition. The operator decided not to apply for ThaiBMA's API (2026-11-23).
  - **No warning release:** the service had already stopped working, so a warning would protect
    only an import that was about to fail anyway.
- **`StaleDataError`** (`settfex.exceptions` and the top level). Only ThaiBMA's roll-back raised
  it.

### Added

- **`settfex.services.bot`: the Bank of Thailand API** (`gateway.api.bot.or.th`), six products:
  - **Interest Rates:** `get_policy_rate`, `get_bibor` (average or per bank), `get_deposit_rates`,
    `get_loan_rates`, `get_interbank_rates`, plus service methods for the external, spot, swap
    and implied tables;
  - **Statistics:** `get_stat_categories`, `get_stat_series_list`, `search_stat_series`,
    `get_stat_observations`. This is any BOT series: THOR, THOR averages, monthly government
    T-bill/bond yields... `KNOWN_SERIES` holds verified codes;
  - **Exchange Rates:** `get_exchange_rates`, `get_reference_rates` (daily, monthly, quarterly,
    annual);
  - **Debt Securities Auction:** `get_bond_auction_results`;
  - **Others:** `get_financial_institution_holidays` (bank holidays, not the SET calendar);
  - **License Check:** `search_licensed_entities`, `get_licensed_entity`, `get_license_document`.
  - Also: the `BankOfThailand` facade, one service class per product (each with `fetch_raw`), and
    the `BotReport` container (`rows`, `header`, computed `has_values`).
- **Tokens: each user's own, one per product.**
  - Free from https://portal.api.bot.or.th; the README has the steps.
  - **Resolved in this order:** `token=` → `BANK_OF_THAILAND_TOKEN_<PRODUCT>` →
    `BANK_OF_THAILAND_TOKEN` → the same names in `.env` (built in; no new dependency).
  - **Never shown:** never logged, never in a repr or an error. A template is in `.env.example`.
- **Exceptions:**
  - `BotTokenMissingError` (`ValueError`);
  - `BotAccessDeniedError` (`HTTPStatusError`): the token is not for this product;
  - `BotApiError` (`FetchError`): an error under HTTP 200;
  - `BotSeriesNotFoundError` (`FetchError`, `NotFoundError`): an unknown series, which BOT answers
    with HTTP 200 and every field null.
- **Verified:** live on 2026-11-23, with one token per product, all 32 operations against the 17
  official OpenAPI documents.
  - The docs get several shapes wrong, so the models follow the API. Details are in
    `docs/settfex/services/bot/bank_of_thailand.md`.
  - Four Interest Rates tables have been empty since 2024-12-27 and still answer 200;
    `has_values` says so.
- **Rates are in percent, not fractions.** BIBOR `1.15` is 1.15 %; a THOR or yield
  `StatObservation.value` of `0.99566` is 0.99566 % (the series' `unit_eng` is `"Percent"`).

### Migration

- **If you used ThaiBMA:** stay on `settfex<1.0` (0.30.1 raises a clear `BlockedError`), or move to
  a lawful source.
- **BOT equivalents for short-term rates:**
  - government T-bill and bond yields, but **monthly** averages
    (`KNOWN_SERIES["government_yield_3m"]`, ...);
  - the daily THOR and THOR averages;
  - daily BIBOR.
- **Nothing else changed** for SET, TFEX or SEC callers.

 - 2026-11-23

**ThaiBMA has started refusing automated access, and settfex now says so.** Since about
2026-11-21, `www.thaibma.or.th` answers every automated request with HTTP 403 and a page reading
"Automated access is not permitted … please use the ThaiBMA API service at
https://apiportal.thaibma.or.th". These are the data owner's terms, so settfex does not work around
them. The ThaiBMA service cannot fetch data any more; this release makes that clear instead of
leaving a bare "HTTP 403".

### Fixed

- **The ThaiBMA service raises `BlockedError` for the refusal page, naming the prohibition and the
  official API.** It used to raise a bare `FetchError("… HTTP 403 …")`.
  - **Detection:** `looks_like_thaibma_refusal()` matches the page's own sentence, in English or
    Thai.
  - **Compatible:** `BlockedError` is a strict subclass of `FetchError`, so every existing handler
    still catches it.
  - **Batches stop:** `fetch_curves` and the history calls stop at the first one, as they do for
    any block page.
  - **Evidence kept:** the page is kept on `exc.body`.
  - **Other statuses:** any other 403 is still a plain `FetchError`.

### Documentation

- **A "not usable since about 2026-11-21" notice** in the ThaiBMA doc, the README, AGENTS.md and
  CLAUDE.md. The live ThaiBMA integration probe is **skipped**: running it would be automated
  access the site forbids.

- **`FinancialStatement.status` is localized by `lang`; the quarter code is not.** The field
  described itself as "Audited/Reviewed/Unaudited", as if English-only.
  - **Thai:** `lang="th"` returns `'ตรวจสอบ'` (audited) / `'สอบทาน'` (reviewed). English returns
    `'Audited'` / `'Reviewed'`.
  - **`fs_type_description`:** `'งบรวม'` / `'Consolidate'` (sic).
  - **`quarter`:** `'9M'` / `'Q9'` are identical in both languages.
  - **`'Unaudited'`** has never been observed in either language, and the docs now say so.
  - **Evidence:** raw payloads, CPALL, 2026-11-19 and 2026-11-23. Asked by a downstream archive
    whose label map had rejected every Thai statement as unmapped.

- **One statement can be posted to SET's news twice.**
  - **The case:** the re-post's headline ends `(Revised Notes)` or `(Edited …)`. Both posts carry
    the `financial-statement` tag, so `filter_by_tag("financial-statement")` can return two items
    for one company and language.
  - **Which post holds the filing:** only one attachment is it. Compare
    `get_news_detail(item).file_path` with the file's path, and do not pick by position.
  - **Evidence:** reported by a downstream archive from live use of 0.30.0, which resolved 8 of 8
    such lookups this way (2026-11-22).

## [0.30.0] - 2026-11-20

### Added

- **`get_news_detail()` / `NewsService.fetch_news_detail()` / `fetch_news_detail_raw()` → the new
  `NewsDetail`: one news item's record, attachment included.**
  - **What it returns:** `download_url` (verbatim), `file_type`, `tag`, `news_datetime`,
    `headline`, `content` (HTML), and the computed **`file_path`**, the attachment's path on
    `weblink.set.or.th`. For a filing, `file_path` is the same string as SEC's
    `Download?FILEID=` (byte-identical files).
  - **What it takes:** a `NewsItem` from `get_news()`, whose id, symbol and language are used, or
    a numeric id.
  - **The endpoint:** `GET /api/set/news/{id}/detail?symbol=&lang=`, found in the site's own
    JavaScript (no index lists it) and live-verified 2026-11-20.
  - **Thai and English are separate items with separate ids,** each linking its own language's
    file. Pass the item's own `lang`.
  - Asked for by a downstream archive, approved by the operator: to tie a statement's
    news-publication time to its exact file when a search window holds 0 or 2+ candidate items.
- **`NewsNotFoundError`** (`settfex.exceptions`), a `FetchError` and a `NotFoundError`. The detail
  endpoint answers an unknown id with HTTP 404 `{"message": "Invalid News [<id>] "}`. A
  non-numeric id raises `ValueError` before any request.

## [0.29.1] - 2026-11-20

### Fixed

- **`SecCompany` can turn the SET fallback off.** 0.29.0 added `set_fallback` to
  `DocumentDownloadService`, `download_sec_document` and `download_sec_documents`, but the facade
  built its download service with the default. So `SecCompany.download()` and `.download_all()`
  always fell back to SET's copy, with no way to stop them. `SecCompany(..., set_fallback=False)`
  now reaches the service. The default is unchanged (`True`). Found while listing upgrade traps
  for a downstream consumer that must keep SEC-served bytes.

## [0.29.0] - 2026-11-20

SEC downloads keep working when SEC cannot serve a file: SET's identical copy at the same path is
fetched instead, and the result says so. Page errors also carry the cookie NAMES that identify
which layer answered. Both were decided by the operator on 2026-11-20 ("ให้ทำ ผู้ใช้งานจะได้ใช้งานได้
ต่อเนื่อง", "do it, so users can keep working without interruption").

### Added

- **The SET fallback for SEC downloads.**
  - **What it does:** when SEC's answer for a `Download?FILEID=<path>` file fails, `download()` /
    `download_all()` fetch SET's copy at `https://weblink.set.or.th/<path>` once.
  - **The trigger:** any `FetchError`, i.e. a "file not found" page, a block or challenge page,
    another page, a non-200, or a transport error.
  - **Why:** on 2026-11-19 at 21:44 ICT SEC answered a known-good file with its "file not found"
    page. SET's copy at 22:07 was the very bytes SEC had served at 20:00.
  - **The paths:** `SET_WEBLINK_FILEID_PREFIXES` (`dat/news/`, `dat/f56/`), the prefixes verified
    byte-identical live: two statement zips, an MD&A pdf and a 42 MB One Report.
    - `dat/annual/` is excluded (unverified).
    - IPOS, `FinancialStatementDownload`, `viewdoc` and `capital.sec.or.th` live elsewhere and are
      never mapped.
  - **Checks:** SET's answer goes through the same page detectors. When it fails too, SEC's error
    is raised, with a PEP 678 note saying what SET answered; a SET 404 there is the strongest
    "really gone" signal.
  - **In a batch:**
    - after SEC's first block page, nothing more goes to SEC, and the remaining files with a SET
      copy come from SET;
    - after SET's first block page, nothing more goes to SET.
- **`DownloadedFile.source`** (`"sec"` / `"set_weblink"`), **`.fallback_reason`** (SEC's error as
  `"<ErrorType>: <message>"`) and **`.requested_url`** (the SEC URL asked for).
- **`set_fallback: bool = True`** on `DocumentDownloadService`, `download_sec_document` and
  `download_sec_documents`. `False` restores the 0.28 behaviour exactly.
- **`set_cookie_names`** on every page error (`UnexpectedPageError` and its subclasses,
  `BlockedError`, `BotChallengeError`), plus the helper `settfex.utils.parsing.set_cookie_names()`.
  - **What it is:** the NAMES of the cookies the answer set, in order. The values are credentials
    and are still never kept; `headers` still drops `Set-Cookie`.
  - **Why:** on 2026-11-19 the name was the clue. Akamai's `ak_bmsc` appeared on a download
    answer, against F5's `TS01…`, and only a downstream archive's raw capture could show it.
  - **Not proof on its own:** `ak_bmsc` also arrives on SEC's genuine "file not found" page
    (observed 2026-11-20 06:25 on a `dat/annual/` path SET also 404s).
- `settfex.services.sec.constants`: `SET_WEBLINK_BASE_URL`, `SET_WEBLINK_REFERER`,
  `SET_WEBLINK_FILEID_PREFIXES`.

### Changed

- **A failing SEC download of a `dat/news/` or `dat/f56/` file now returns SET's copy by default.**
  - **The change:** where 0.28 raised `SoftNotFoundError`, `BlockedError`, `BotChallengeError`,
    `UnexpectedPageError` or `FetchError`, it now returns the same file from SET, marked
    `source="set_weblink"`. A batch blocked by SEC now finishes from SET's copies, where it
    recorded the rest as "not requested".
  - **Why there is no warning period:**
    - no `except` stops catching anything. The same errors are raised when SET cannot serve the
      file either;
    - the return type is unchanged;
    - what is returned is the identical file.
    The deprecation policy does not name "raise less often" explicitly. It is applied here on the
    operator's decision that uninterrupted downloads outweigh a warning period.
  - **Who should opt out:** a caller whose rules require SEC-served bytes passes
    `set_fallback=False`, or checks `DownloadedFile.source`.

### Documentation

- **`ak_bmsc` on a "file not found" page is not proof of refusal:** SEC's genuine not-found page
  carries it too (2026-11-20 06:25). SEC doc gotcha 5 now says so.
- **The 0.28.0 note that SEC downloads were "unaffected" by the Akamai layer was too strong.**
  - **What happened:** at 2026-11-19 21:45 ICT a downstream consumer's known-good
    `Download?FILEID=` URL answered SEC's 118-byte "file not found" page under HTTP 200, and that
    answer carried Akamai's `ak_bmsc` cookie, a first on the download leg.
  - **A normal download 18 minutes later:** at 22:03 another known file downloaded normally,
    byte-identical to its morning copy.
  - **The not-found was false:** at 22:07 `weblink.set.or.th` at the same path served the bytes
    SEC had served at 20:00 (443,209 B, same sha256), so the file existed.
  - **Not established:** whether the bot layer or SEC's backend refused it.
  - **The docs now say:** "mostly unaffected, with one exception", and a SET `weblink` copy at the
    same path can check a `SoftNotFoundError` on a statement (`docs/settfex/services/sec/financial_report.md`).

## [0.28.0] - 2026-11-19

Two SEC answers a caller could not tell apart, from a downstream archive's reports: a bot-management challenge, and an off-host redirect. **Additive:** nothing a 0.27.x caller catches stops catching. Built from that archive's captured page and recorded bytes. One live listing call on 2026-11-19 09:05 ICT confirmed the normal path is unaffected (no challenge was active at that moment).

### Added

- **`BotChallengeError`** (`settfex.utils.parsing`), a `BlockedError` subclass for a
  bot-management **challenge** page. Since 2026-11-11, `market.sec.or.th`'s iDisc listing GET
  **sometimes** answers a client that does not run JavaScript with **HTTP 200** `text/html`:
  Akamai Bot Manager's interstitial. It is a `<meta refresh>` carrying a `bm-verify` token, plus a
  script that POSTs the token with a proof of work to `/_sec/verify`, behind a SEC-branded loading
  animation.
  - **When it started:** with an SEC infrastructure change on the night of 2026-11-10/11, per a
    downstream archive's response headers. The listing's F5 cookies (`TS01…`) were replaced by
    Akamai's `ak_bmsc`, and HTTP/3 `alt-svc`, HSTS and a CSP appeared.
  - **It is not a maintenance page:** a browser on the same IP saw the normal listing on 11-17 and
    11-19. SEC's maintenance answers in that period came from `capital.sec.or.th` (via
    `maintenance.sec.or.th`, or an Azure fallback), a different host.
  - **It is intermittent:** on 2026-11-19 a settfex listing passed at 09:05 ICT, and three bare
    GETs from the same IP were challenged at 09:10-09:11.
  - **Keeping the `ak_bmsc` cookie does not clear it** (tested, two GETs on one session): it waits
    for the script's proof of work. That is why SET-style cookie warming cannot help here. Until now the listing surfaced it as
  `FetchError("SEC search page returned no __VIEWSTATE token — the page structure may have
  changed…")` with no status, so a challenge was indistinguishable from a site redesign. A download
  with no `Content-Type` would have accepted it as the document.
  - It is recognised (both `bm-verify` and `/_sec/verify` in a body of at most 8 KB) and **never
    solved**: the refresh is not followed, the script is not run, the token is not sent.
  - The fetcher raises it for any 2xx (listings, ViewMore, downloads, Form 59), and the download
    path for any status. Never retried.
  - Evidence: status, URL, headers without `Set-Cookie` (`ak_bmsc`), the body with its
    `bm-verify` token screened, and the elapsed time.
  - Being a `BlockedError` (and so an `UnexpectedPageError`, `ParseError` and `FetchError`), every
    existing "stop and back off" handler and the batch stops catch it unchanged.
  - The test fixture is the downstream archive's real capture, copied verbatim.
- **`OffHostRedirectError`** (`settfex.exceptions`), an `UnexpectedPageError`. The old-format
  download's `capital.sec.or.th/tmp/<id>.zip` fetch followed redirects to any host. A downstream
  archive's raw-byte capture (2026-10-09) showed BigIP answering it, for some filings, with an
  HTTP/1.0 302 to an Azure host serving SEC's maintenance page. libcurl followed it, the Azure host
  answered 505, and the error said `Failed to download http://capital.sec.or.th/tmp/…: HTTP 505`,
  a status from a host the message never named.
  - Redirects are now followed only while they stay on the host (at most 5); an off-host one raises
    this error before any request leaves the host, carrying `location` and `target_host`. The same
    rule the JavaScript indirection already applied.
- **`AsyncDataFetcher.fetch(..., follow_redirects=True)`**: `False` returns a 3xx as the response.
  It requires `use_session=False`; a persistent session raises `NotImplementedError`.

### Changed

- **A download error names the host that answered** when a followed redirect left the requested
  one (`Failed to download <url>: HTTP 505 (answered by <host>)`). When the hosts match, the message
  is exactly as before.

### Documentation

- **Where to download a financial statement: SEC or SET's link, and why settfex uses SEC.**
  Verified live 2026-11-19 (`docs/settfex/services/sec/financial_report.md`, and the
  `download_url` section of `docs/settfex/services/set/financial.md`).
  - **The SET factsheet's `download_url` is the same zip.** It is on `weblink.set.or.th`, at the
    same `dat/news/…` path as SEC's `Download?FILEID=`, with **identical bytes** (CPALL Q3/2569,
    sha256 `d61e0115…`). It is also the link behind the "งบการเงินล่าสุด" (latest financial
    statements) button on SET's quote page.
  - **Why settfex downloads from SEC:**
    - full history (SET's API lists five periods);
    - five filing categories (SET: statements only);
    - the completeness checks;
    - it is the record SET mirrors.
  - **When SET's link is the better route:** the latest statements while the SEC listing is
    challenged, because the SET host is not behind Akamai.
  - **SET's copy is not earlier:** the SET news item came about 3.5 h after the file's stamp, and
    the factsheet lags further.
  - The `9M` quarter code is now documented.
- **How unreliable `get_holidays()` is, measured.** A downstream consumer polled it once every
  30 minutes for 72 h on 0.26.3 (2026-11-04 19:20 → 11-07 19:33 ICT): **13 of 145 calls succeeded
  (9.0%)**, every typed failure was a 401, at least two calls succeeded on every day, and the
  longest gap was 17 h. AGENTS.md, README and the CLAUDE.md gotcha now say that one call usually
  fails, and that callers should poll on a schedule and keep the last good calendar. 401 stays
  un-retried: a retry would multiply load on an endpoint that degrades under polling, while daily
  freshness already holds without one.

## [0.27.0] - 2026-11-04

An unknown TFEX series gets its own "not found" error, and the holiday docs stop calling a
working endpoint dead. **Additive:** nothing a 0.26.x caller catches stops catching.

### Added

- **`SeriesNotFoundError`** (`settfex.exceptions`), raised by `get_trading_statistics()` and
  `get_underlying_price()` (and their service and `_raw` methods) when TFEX answers **HTTP 404**,
  i.e. the series symbol is unknown. Live-probed 2026-11-03: `ZZZZ99` answers 404 on both
  endpoints. Until now that reached callers as a plain `HTTPStatusError(404)`, while SET stock
  endpoints raise `SymbolNotFoundError`. So `except NotFoundError`, the library-wide "do not
  retry" catch, caught a bad stock symbol and silently missed every bad TFEX series. A downstream
  consumer nearly shipped exactly that catch.
  - It is `SeriesNotFoundError(HTTPStatusError, NotFoundError)`: a **strict subclass** of what was
    raised before, keeping `status_code`, `url` and `symbol`. So every `except HTTPStatusError` /
    `except FetchError` still catches it. Additive under the deprecation policy, hence a minor
    release and no warning period.
  - Keying on `exc.status_code == 404` works on every version.
  - Only a 404 is converted; every other status stays a plain `HTTPStatusError`, so a 503 is never
    mistaken for "does not exist". The series **list** takes no symbol, so its 404 means a wrong
    route and is unchanged.
  - ⚠️ settfex's `HTTPStatusError` has the **same name** as httpx's and is a different class; import
    it from `settfex.exceptions`. A downstream consumer's `except httpx.HTTPStatusError` had never
    fired.

### Fixed

- **A test fixture that expired with the cookie it copied** (`tests/utils/test_session_manager.py`,
  test-only). 0.26.3's cookie tests used the absolute expiry timestamps of a live 2026-11-02 jar,
  and `charlot`'s (a ~1-day cookie) passed at 2026-11-03 20:42 ICT. An expired cookie is dropped
  from the jar, so the leak test failed on main the next day with no code change. Expiries are now
  relative to the test's own clock, with the live lifetimes kept (~1 day, ~1 year, session). The
  library was never affected.

### Changed

- **`get_holidays()`'s 401 message no longer says the endpoint is down.** It said that since
  2026-09-20 the endpoint "has answered 401 for the CURRENT year", and README and AGENTS.md said
  the call "cannot succeed". Both claims came from settfex's own probes (#140, closed as
  persistent). But a downstream consumer's poller, running every 30 minutes, banked at least one
  successful response on every logged day from 2026-09-15 to 2026-11-02 (32 dates; first reported
  as 36, recounted), and three live calls on 2026-11-03 (on 0.15.1 and 0.26.3) all returned 2026's
  20 holidays. The current-year 401 is **intermittent, not persistent**. The message now says so,
  and says to retry later rather than in a loop: the endpoint degrades under polling, so a 401 is
  still not retried internally.

### Documentation

- **"Upgrading from 0.3.x, 0.15.x or 0.17.x"** at the top of this file. It collects everything
  between those lines and the latest release that can change what calling code sees. Built from
  a mechanical diff of the public API (functions, parameters, model fields and exception classes,
  with annotation-only changes ignored) and checked against four downstream consumers.
- An **Errors** table in `docs/settfex/services/tfex/trading_statistics.md`.

## [0.26.3] - 2026-11-02

Cookie hardening for the session cache. No API change; one extra warm-up per site after upgrading.

### Security

- **A cached session's cookies are sent only to the domain they were issued for**
  (`settfex.utils.session_manager`). The cache kept only name → value, and a restore set each
  cookie with **no domain**. curl_cffi binds a domain-less cookie to the host of the first request
  that carries it, so the first request after a restore decided where a site's cookies went, even to
  a foreign host. A loopback test (two hostnames resolved to 127.0.0.1) showed the restored SET
  cookies reaching `attacker.example` on 0.26.2.
  - The cache now stores each cookie's domain, host-only flag, path, secure flag and expiry
    (`cookie_jar`), and a restore rebuilds exactly that. It keeps writing the plain `cookies` map, so
    0.26.1/0.26.2 processes sharing the directory still read it.
  - An entry from 0.26.2 or older (no `cookie_jar`) is a cache miss: one anonymous warm-up after
    upgrading, then the row is rewritten. So is a row holding a malformed cookie or one outside the
    site's own domain (`set.or.th`, `tfex.co.th`, `settrade.com`).
  - Verified live on 2026-11-02, 12 requests in all. First, one warm-up per site showed what each
    site issues: `.set.or.th` / `.tfex.co.th` / `.settrade.com`, plus a host-only `charlot` on the
    `www.` host. Then a cold process (warm-up, save, one real call per site) and a second process
    restoring from that cache with no warm-up; all six calls returned data.
- **`get_session_for_url()` matches the URL's hostname, not a substring of the whole URL.**
  `https://evil.example/?next=www.settrade.com` used to route to the Settrade session, and
  `settrade.com.evil.example` would have too. A host must now equal the site's domain or be a
  subdomain of it; anything else uses the SET session, as before.

## [0.26.2] - 2026-11-02

Two logging fixes, and a Security workflow that now audits every extra. No API change.

### Fixed

- **With settfex logging enabled, a failed request whose error text contained braces raised
  `KeyError` instead of its own error** (`settfex.utils.data_fetcher`). The standalone request path
  logged with `logger.error(f"...{e}", exc_info=True)`. `exc_info` is a stdlib-logging argument:
  loguru treats any keyword as a format argument and ran `str.format()` on the already-interpolated
  message, so an error such as `"... {'k': 1} ..."` made the logging call itself raise. That
  replaced the real error, which was never re-raised. The error is now passed as an argument
  (`logger.error("Request failed: {}", e)`). No traceback is logged, deliberately: with
  `setup_logger()`'s `diagnose=True` a traceback would print frame locals. Only reachable after
  `logger.enable("settfex")` or `setup_logger()`, because settfex logging has been off by default
  since 0.24.2. Found while comparing security findings with a sibling library.

### Security

- **`setup_logger()` no longer prints variable values in logged tracebacks**
  (`settfex.utils.logging`). Both sinks it adds (console and `log_file`) used loguru's
  `diagnose=True`, which annotates every traceback frame with its local variables. loguru itself
  advises against that in production, because it leaks data: a caller's `logger.exception()` whose
  traceback ran through a frame holding a cookie or token would write the value to the console and
  the log file. Both sinks now use `diagnose=False`; `backtrace=True` stays, because it only
  extends the frame list. loguru's own default stderr handler belongs to the host process, and
  `setup_logger()` still never removes a handler it did not add. Remove it yourself if you need the
  same guarantee there. A test drives a real `logger.exception()` through a frame holding a secret
  and asserts it reaches neither sink.
- **The Security workflow now audits every extra** (`--all-extras`). It used to sync only the dev
  group, so the `examples` extra (jupyter, notebook, matplotlib) was never audited. A full-lock
  audit found 103 advisories in 9 packages there, all now bumped in `uv.lock` (pillow 13.0.0,
  tornado 6.6, mistune 3.4.0, soupsieve 2.9.2, nbconvert 7.17.2, anyio 4.14.2, bleach 6.4.0,
  fonttools 4.68.0, jupyter-server 2.21.1). Lock-only: the published wheel's requirements are
  unchanged, and `pip install settfex[examples]` always resolved current versions.

## [0.26.1] - 2026-11-02

**Security: settfex no longer depends on `diskcache`, and nothing it caches is ever unpickled.**
The same fix is released for the older lines that consumers still pin, as 0.17.1, 0.15.1 and
0.3.1, so each can take a patch bump instead of migrating across 0.24.0.

### Security

- **The session cache no longer unpickles anything, and `diskcache` is no longer a dependency**
  (`settfex.utils.session_cache`). `diskcache` reads cached values back with pickle
  (PYSEC-2026-2447 / CVE-2025-69872 / GHSA-w8v5-vhqr-4h9v). It has no fixed release, and upstream
  has been dormant since 2023, so anyone able to write into the cache directory could execute code
  in the process that read it. Every consumer's pip-audit flagged it on a runtime dependency.
  - The store is now stdlib `sqlite3` holding JSON text (`sessions.sqlite3`, WAL, created `0600`
    inside the `0700` directory). A row that is not a JSON object is a cache miss, never code.
  - The pre-0.26.1 `cache.db` is never opened, so it is never unpickled. A session warms up once
    after the upgrade, and an INFO line says the old file can be deleted.
  - `SessionCache`'s API is unchanged (the same methods and parameters), and so is
    `SessionManager`.
  - settfex's own Security workflow no longer needs an ignore. This release also moves four
    packages that `pip-audit` flagged in `uv.lock`, one commit each: `certifi` 2026.10.23 (a
    `curl-cffi` dependency), plus `virtualenv` 21.14.13, `filelock` 4.2.6 and `msgpack` 1.2.4
    (dev tools only). After these bumps `pip-audit` reports no known vulnerabilities. None of them
    is a floor in `pyproject.toml`, so the only change to the published wheel's requirements is
    the removal of `diskcache`.

## [0.26.0] - 2026-10-08

**SEC Form 59 arrives: directors' and executives' trades, with the report behind each one.**
- **Downloads:** a download that answers with a page instead of a file now says which page it
  was and carries the answer.
- **Analyst consensus:** the deprecation announced in 0.25.0 makes its change. An unlisted symbol
  on the consensus summary raises.
- **Fixed:** a Thai SEC date on a leap day is no longer lost.

Nothing is removed from the public API. One behaviour change completes its warning period (see
**Changed**).

### Added

- **SEC Form 59 (แบบ 59): directors' and executives' trades** (`settfex.services.sec`, top-level
  `get_executive_trades` / `get_executive_trade_report`). Three tiers for the listing
  (`get_executive_trades`, `fetch_executive_trades`, `fetch_executive_trades_raw`) and three for the
  report behind each row (`get_executive_trade_report`, `fetch_executive_trade_report`, `…_raw`).
  - **Who traded vs who filed:** `reporter_name` vs `executor_name`/`executor_id`, with `is_self`.
  - **Duplicates are marked, not dropped** (`duplicate_of`, `duplicate_basis`). A row is a copy
    when its report's holdings match another's, or when the same trader appears under a different
    reporter with the same trade (`executor_own_row`: the trader filed the trade themselves, the
    spouse case; `executor`: e.g. one company reported by two executives). Rows from the same
    reporter are never merged that way, so a same-reporter re-filing is counted twice (documented).
    `holding_conflict` (`bool | None`) flags a trader-rule merge whose holdings disagree; it is
    `None` when a report was not fetched. All 28 September 2026 pairs are pinned.
  - **Revoked filings are kept and marked** (`is_revoked`), never counted; a transaction the report
    marks `CANCELED` is void too. `economic_trades()` drops copies and void rows.
  - **No silent truncation:** the search page shows at most 100 rows, so the service reads the
    site's "display all results" page, and every response's stated count must equal the rows parsed,
    or `ParseError`. The URL builder refuses to build that page without dates: undated, it is the
    whole database (70 MB).
  - **Fail-loud cells:** an unknown layout, a bracketed amount or an unparseable number or date
    raises. Real absences (`-` price, an empty date, the 19% of history without a link) come back as
    `None`.
  - **`with_details=True`** adds holdings before and after, the unrounded average price, the trading
    channel and broker, the counterparty and `holding_consistent`. That is one request per distinct
    report, at most 100 per call. A failed report is recorded on `detail_failures`; a block page
    stops everything.
  - **Output:** `to_table()` renders the agreed Thai summary; `to_dataframe()` needs the
    `dataframe` extra.
  - Docs: `docs/settfex/services/sec/executive_trades.md`.
- **A download that answers with a page instead of a file says which page it was, and carries
  the answer** (#135). Three `FetchError` subclasses, with the messages 0.25.0 raised as plain
  `FetchError`s, so every existing `except` keeps catching:
  - `UnexpectedPageError` — any HTML where a document was expected, including an HTML error page
    under a non-200 status. The common base of the other two.
  - `SoftNotFoundError` — the host's "file not found" page, with `.matched_marker`
    (`"sec-thai"` / `"generic-not-found"`). **Deliberately not a `NotFoundError`**: it has been
    wrong (below).
  - `BlockedError` gains `UnexpectedPageError` as a second base (after its 0.25.0 ones), and the
    SEC download path now recognises the block page under **any** status, not only 2xx. JSON
    endpoints still report a non-2xx as `HTTPStatusError`.
  Each carries `url`, `final_url`, `status_code`, `content_type`, `headers` (without
  `Set-Cookie`, `Cookie`, `Authorization`, `Proxy-Authorization`), `body` — the first 8,192 bytes,
  support ID screened, the block detector's own cap — with `body_truncated`, and
  `elapsed_seconds`.
- `DownloadedFile.elapsed_seconds` and `FailedDownload.status_code`.
- `SOFT_404_MARKERS` and `SOFT_404_WINDOW_BYTES` in `settfex.services.sec.constants`: the
  soft-404 rule, documented so a caller can reason about it.

  **Why:** a downstream consumer saw four non-document HTML answers in a row (HTTP 200,
  `text/html`) and could not tell a WAF block page — back off for days — from an upstream error
  page — retry the next night: the body was discarded before raising. The same consumer saw sixty
  consecutive soft-404s, each ~38 s instead of ~3 s, for files that all downloaded the next
  evening; the rule matches the SEC's Thai text **or any "not found"** in the first 400 bytes.

### Changed

- **`get_consensus_overall()` / `fetch_overall()` raise `SymbolNotFoundError` for a symbol that is
  not listed on SET.** Settrade answers that symbol, and a listed symbol with no analyst coverage,
  with the same empty summary under HTTP 200; the SET stock list tells them apart.
  - 0.25.0 warned (`DeprecationWarning`, registry id `consensus-overall-unknown-symbol`) and
    returned the empty summary.
  - The error carries `status_code=200`, the normalized `symbol` and a `suggestion`. It is a
    `NotFoundError`, so catch `NotFoundError` and do not retry.
  - `count == 0` now means a listed symbol without coverage.
  - The whole-market call (`symbol=None`) is unchanged.
- `FailedDownload.error_type` names the new subclass (`"SoftNotFoundError"`,
  `"UnexpectedPageError"`, `"BlockedError"`) where it said `"FetchError"`. The message is
  unchanged; a filter on the class-name **string** needs updating.

### Removed

- The deprecation registry entry `consensus-overall-unknown-symbol`, its change made (above). The
  registry (`settfex.deprecations.DEPRECATIONS`) is empty.
- The README's "Upgrading to 0.24" notice, kept for two minor releases as planned. The permanent
  copy is the 0.24.0 **Data completeness advisory** below, still linked from the README.

### Fixed

- **A Thai SEC date on a leap day was lost** (`settfex.services.sec.utils.parse_dmy_date`). The
  Buddhist-era conversion ran *after* the date was built in the B.E. year, and 543 is 3 mod 4, so
  a B.E. year is a Gregorian leap year exactly when its C.E. year is not. `29/02/2567`, the real
  2024-02-29 (a Thursday), was rejected as "day out of range" and came back `None`: a Thai SEC
  listing row received or dated that day had `receive_date` / `as_of` silently empty. The
  impossible `29/02/2568` was accepted in 2568 and then escaped as a bare `ValueError`. The year is
  now converted first. Malformed or impossible input still returns `None`, as documented: nothing
  that parsed before parses differently, except the leap days that used to be lost. The Form 59
  listing alone carries 92 such rows (55 on 29/02/2567, 37 on 29/02/2559).

### Known issues

- **The SEC's Thai listing page prints a 29 February filing as 28 February** (upstream). A Thai
  B.E. year is never a Gregorian leap year, and the page appears to clamp the day. 103 Thai MD&A
  rows from 2024-02-29 carry 2024-02-28, and the FILEID shows the true date. settfex parses the
  page faithfully. A cross-check is proposed in #153.
- **Form 59: a trade one reporter filed twice is counted twice** by `economic_trades()`. Proposal:
  #154.

## [0.25.0] - 2026-09-23

The seven items the 0.25.0 backlog on #135 held, plus two defects the 2026-09-23 checklist audit on
#135 found on the way. Nothing is removed and no exception leaves its family; one behaviour starts
its deprecation period (see **Deprecated**).

### Added

- **`NotFoundError`** (`settfex.exceptions`, also top-level): one catch for "that name does not
  exist". `SymbolNotFoundError` (a `FetchError`) and `CompanyNotFoundError` (a `ValueError`) are
  both `NotFoundError`s now, **without moving family** — every handler written before keeps
  working. Catch it *before* `FetchError`: a retry handler written as `except FetchError` used to
  retry a SET typo forever. Moving `SymbolNotFoundError` out of `FetchError` would break existing
  handlers, so that stays a 1.0 decision (#135).
- **`BlockedError`** (`settfex.utils.parsing`): a bot-protection block page is now named for what
  it is. The fetcher recognises SEC's BIG-IP ASM page (`<title>Request Rejected</title>` plus
  `Your support ID is:`) on the first 2xx that carries it and raises **without retrying** —
  retrying deepens a block. It carries `url`, `status_code`, `content_type`, the headers minus
  `Set-Cookie`, and the page itself with its support ID screened (kept out of `str(exc)`), so the
  next real block yields the byte-exact fixture the synthetic test page stands in for. A
  `ResponseParseError` subclass, so every handler that caught a block page before still does —
  which also makes it a `ValueError`: **catch `BlockedError` before `ValueError`**. Only the SEC
  page is recognised; no SET/Incapsula block page has ever been captured. Built from the recorded
  markers with **zero live requests** (a single polite request cannot reproduce a block page, and
  tripping the WAF on purpose would block the IP other workloads share).
- **Batches stop at the first block.** `download_all`, ThaiBMA `fetch_curves` and ThaiBMA history
  send nothing more once a request comes back blocked. Items not yet requested are recorded as
  failures — `FailedDownload(error_type="BlockedError", error="not requested: …")`, or a year on
  `missing_years` — so the return shape is unchanged.
- **`setup_logger(filter=None)`**: passed to both sinks as loguru's own `filter`.
  `filter="settfex"` gives settfex-only sinks, which is what an application that also logs through
  loguru wants (#146 follow-up). The default stays unfiltered, as documented in 0.24.2.
- **`settfex.deprecations`**: the registry every `DeprecationWarning` now goes through
  (`DEPRECATIONS`, `warn_deprecated`). The L1 golden records it by content (format 2), and
  `tests/test_deprecations.py` triggers every entry, bans any other `warnings.warn` in the
  package, and fails once an entry's `changes_in` release arrives. The warning names the caller's
  line, not settfex's.
- **`.github/workflows/live-smoke.yml`** — a weekly run of the integration probes on a Thailand
  self-hosted runner, **inert**: nothing runs until a runner labelled `thailand` is registered and
  the repository variable `LIVE_SMOKE_ENABLED` is `true`. Its header states the two reasons it
  ships switched off (the home egress IP is shared with production capture; the repository is
  public). With it, `SETTFEX_LIVE_BUDGET=N` caps request attempts in any live run
  (`tests/integration/conftest.py`).

### Changed

- **Analyst consensus tells an unknown symbol from an uncovered one.** Settrade answers both with
  HTTP 500 on the table and an empty list on the summary. On a table 500 the SET stock list now
  decides — the in-process one if `get_stock_list()` already ran, otherwise **one** load per event
  loop (no index enrichment, no retries; a failed load answers "unknowable" and is not repeated) —
  and a symbol that is **not listed** raises `SymbolNotFoundError(status_code=500)` with a real
  `.suggestion`. A listed symbol with no coverage stays the plain `FetchError(500)` it always was,
  and the whole-market summary is never classified. Additive under the deprecation policy's new
  sentence: raising a strict subclass that keeps every documented attribute is not a change.
- **The deprecation policy says how a deprecation is declared**, and its claim that the golden
  records warnings is now true. Until 0.25.0 it asserted the golden pinned `DeprecationWarning`s;
  the generator recorded none, and no warning existed yet to notice.
- **README links work on PyPI.** 87 relative links (docs, examples, `AGENTS.md`, `CHANGELOG.md`)
  are absolute `blob/main` / `tree/main` URLs; PyPI resolves nothing relative.
  `tests/test_readme_links.py` now forbids relative links, checks every repo link's target exists,
  and scopes its tag-pin rule to CHANGELOG anchors — docs links deliberately follow `main`.
- **The live holiday probe makes one attempt.** `test_live_set_holidays` used a 7-attempt ladder
  meant for the transient 401, which 0.24.1 stopped retrying; it only ever fired on 403/429, the
  WAF signals the politeness rule says never to retry.
- The fault-injection matrix gains a **raised transport error** (`FetchError` from a connection
  reset, as the real fetcher raises once its retries are spent). Every earlier fault was a
  *response*; all 33 entry points now also pass against a request that never completes.
- `AsyncDataFetcher.fetch()` documents that a non-2xx status is **returned**, not raised.

### Deprecated

- **`get_consensus_overall()` / `fetch_overall()` for a symbol that is not listed on SET.** It
  answers with an empty summary (`count == 0`) — the same answer as a listed symbol with no
  coverage — and now emits a `DeprecationWarning` (registry id
  `consensus-overall-unknown-symbol`). **In 0.26.0 it raises `SymbolNotFoundError`.** Wrap the
  call in `except NotFoundError` to be ready. `fetch_overall_raw()` never warns.

### Fixed

- **A WAF block page was saved to disk as the requested filing.** The download guard rejected
  HTML only when the response said it was HTML, and the observed BIG-IP page carries no
  `Content-Type` — so `download()` returned its 242 bytes as a `DownloadedFile` and `download_all`
  wrote them under the filing's filename. Found by the 2026-09-23 checklist audit on #135; closed
  by `BlockedError`.
- **A "display all results" (ViewMore) page could reduce a section's rows (U-7).** A successful page
  replaced the inline rows with no comparison, so a short or placeholder-only page deleted rows
  while `has_losses` stayed `False`; and a page that failed to *map* raised out of the loop, so the
  whole report code landed on `failed_codes` and every sibling category lost its rows. Both now
  degrade like an unusable page: inline rows kept, a `DegradedSection` recorded, the inline
  page's reported count left for `completeness()`. The rule is a count, not file identity. A
  single-code listing that used to raise `ParseError` here now returns with `has_losses` — the
  behaviour the 0.22.x notes already described.

### Dependencies

- **pandas 3.0.5 → 3.0.6** (dev group; `dataframe` / `examples` extras keep their `>=2.0.0` floor,
  so installs were never held back). Lock-only: the pandas entry alone moved — +16 wheels are
  upstream's new `cp315`/`cp315t` builds — and upstream's 8 regression fixes and 2 bug fixes touch
  no API settfex calls. Merged as #145 on 2026-09-23.

### Migration to 0.25

- **Catch `NotFoundError` before `FetchError`** wherever you retry on `FetchError`.
- **Catch `BlockedError` before `ValueError`** if you treat `ValueError` as bad input — and never
  retry it.
- A test that pins `type(e) is FetchError` for an analyst-consensus 500 still passes for a listed
  symbol; for an unlisted one the type is now `SymbolNotFoundError` (`isinstance(e, FetchError)`
  still holds).
- If your application logs through loguru, prefer `setup_logger(filter="settfex")` — or no
  `setup_logger` at all and `logger.enable("settfex")` after `import settfex`.
- Before 0.26.0: stop relying on `get_consensus_overall(unknown)` returning an empty summary.

## [0.24.2] - 2026-09-22

### Fixed

- **settfex destroyed the host application's loguru handlers at import**
  ([#146](https://github.com/lumduan/settfex/issues/146)). `settfex/utils/logging.py` ran
  `setup_logger(level="ERROR")` at module import, and `setup_logger()` called `logger.remove()`
  **with no argument** — which removes *every* handler in the process, not just settfex's. Because
  `settfex/utils/__init__.py` imports that module, **any** import path into settfex triggered it.

  A host that had configured loguru before importing settfex lost:

  - its **file sinks entirely — including `ERROR`**, not just `WARNING`/`INFO`;
  - everything below `ERROR` on any sink;
  - control of its own output format, because settfex's handler became the only one in the
    process and re-rendered the host's surviving records in settfex's format.

  Nothing raised and nothing was logged about it, so the first symptom was usually an empty log
  file.

  Now: **settfex touches no handlers at import**, and the package root calls
  `logger.disable("settfex")` so the library is silent unless asked. `setup_logger()` keeps its
  signature, enables settfex, and removes **only the handler ids it added itself** — so calling it
  repeatedly neither accumulates sinks nor takes one of yours.

### Changed

- **settfex's own log lines no longer appear by default.** Errors are still **raised as
  exceptions** — only the printing changed. Opt in with either:

  ```python
  from settfex.utils.logging import setup_logger
  setup_logger(level="INFO")          # settfex configures logging for you

  import settfex                      # import FIRST
  from loguru import logger
  logger.enable("settfex")            # or route settfex through sinks you already have
  ```

  ⚠️ **`logger.enable("settfex")` must come after `import settfex`.** settfex disables itself at
  import and in loguru the later call wins, so an `enable()` issued before the import — at
  application startup, with settfex imported lazily later — is **silently undone**. Nothing
  raises; the logs simply never appear.

  ⚠️ **`setup_logger()` installs unfiltered sinks** — they receive every record in the process,
  including your application's, and print them in settfex's format. If you already configure
  loguru yourself, prefer `logger.enable("settfex")`. A `filter` option is under consideration for
  0.25.0; adding one now would be new public API, and filtering by default would silence callers
  who use `setup_logger()`/`get_logger()` for their own application logs.

## [0.24.1] - 2026-09-21

### Fixed

- **`get_holidays()` no longer retries an HTTP 401** — it raises on the first one. 401 is this
  endpoint's only failure code and it is ambiguous (an unserved year and a transient blip look
  identical), so retrying it looked like the safe choice. Two facts make it the wrong one:

  - the endpoint **degrades under polling** — success falls from ~100% cold to ~35% after ~50
    requests and ~12% after ~150, recovering only when left idle. A retry therefore makes the next
    attempt *less* likely to succeed, so the ladder worked against itself;
  - against the persistent 401 described below it bought nothing and cost **~128 s per call** at
    the default `max_retries=3`.

  **The raised type and status are unchanged** — `FetchError` with `status_code=401`, via
  `raise_for_status` — so `except FetchError` handlers behave exactly as before and this stays a
  patch. Only the latency changes: one request instead of `max_retries + 1`. The message now names
  the upstream issue, so a caller can tell at a glance that it is not their bug.

  `403` and `429` are still retried. Neither has been observed on this endpoint, and both are
  ordinary transient statuses elsewhere — narrowing further would be a change nothing asked for.

### Documentation

- **A flagged company match can still be the wrong company — the advisory's verification step was
  corrected.** `CompanyMatch.is_primary` means the SEC site resolved your query as **its own**
  identifier. SEC abbreviations and SET tickers are **separate namespaces and they collide**:

  ```
  search_companies("PMC") ->
    [       ] 0000019528  EPMC COMPANY LIMITED
    [       ] 0000003476  JP MORGAN CHASE BANK BANGKOK BRANCH
    [       ] 0000033140  PMC LABEL MATERIAL PUBLIC COMPANY LIMITED   <- the SET-listed company
    [       ] 0000007483  PMCC (THAILAND)
    [PRIMARY] 0000007988  PORT AND MARINE CORPORATION (P.A.M.) CO LTD <- what you get
  ```

  The flagged row is unlisted and files nothing; the listed company is **not** flagged. This is the
  mirror of the `UBOT` → `KUBOTA` case 0.24.0 closed — there **no** candidate was flagged, so it
  could raise. Here one **is**, so nothing detects it.

  0.24.0's advisory suggested verifying a stored record by re-resolving the ticker and comparing
  `unique_id`. **That check can pass on data that is wrong**: for `PMC` both sides give
  `0000007988` and the record looks confirmed. A `unique_id` match proves resolution is
  *deterministic*, not *correct*. **Compare `company_name` against the issuer you intended**,
  allowing for case and small spelling differences — the autocomplete writes `PMC LABEL MATERIAL`
  where the stock list says `PMC Label Materials`, so exact equality rejects the right company.

  Documented on `resolve_company`, in the README, and as a correction on the pinned advisory
  (#142). **No behaviour changed** — a caller-side identity check is proposed for 0.25.0. The
  `v0.24.0` tag stays exactly as released; this entry is the correction of record.

### Known issues

- **`get_holidays()` is currently broken by an upstream change, and upgrading does not fix it**
  ([#140](https://github.com/lumduan/settfex/issues/140)). Since 2026-09-20 the SET endpoint has
  answered **HTTP 401 for the current year** — and the current year is the *only* year it serves
  (2024, 2025, 2027 and 2028 all answer 401 by design). Re-tested 2026-09-21 at 17:05 and 17:10
  ICT after a >24-hour cooldown: both 401, so it is a change rather than a blip. It is not a client
  regression — the same failure reproduced identically on 0.23.0 and 0.24.0rc1.

  0.24.1 only makes the failure **fast and legible**; it cannot make the endpoint work. Weekend and
  holiday logic that depends on `get_holidays()` needs another source until SET restores it.

## [0.24.0] - 2026-09-21

The one breaking release of the silent-loss cycle. 0.22.0–0.23.0 closed the SEC listing path
case by case; this one closes the **class** — library-wide — and redesigns the two container types
whose design made a loss invisible even after it had been recorded.

Published first as **`0.24.0rc1`** ([pre-release](https://pypi.org/project/settfex/0.24.0rc1/)) and
validated offline by the downstream consumer that reported this whole class of bug. That validation
found two further defects, both fixed here: the `__getitem__` typing collapse and the lone
unflagged company match.

The whole cycle reduces to one rule, and the fault matrix that lands here is built to keep it true:

> a response is silently lost ⟺ **(nothing checks the HTTP status)** AND **(the response model
> validates the error body)**

Sweeping 33 public entry points × 5 injected faults found **15** paths where both held. All 165
cells now pass, plus 10 more asserting the signal survives the way *out*.

### Data completeness advisory

**If you persisted results from settfex before 0.24.0, check them.** Most of the defects below
returned a *successful-looking* answer, and for most nothing above DEBUG was logged — so **your
logs are not a reliable index of which calls were affected**. Some do leave a trace: from 0.22.0
the listing began emitting shortfall WARNINGs, and row 12 raised outright. They are ordered **wrong
data first**: a wrong answer is worse than a missing one, because nothing downstream can detect it.

🔴 *wrong* = the value returned was incorrect · 🟠 *missing* = the value was incomplete.

| # | Kind | Function(s) | Affected | Symptom | Fixed |
|---|---|---|---|---|---|
| 1 | 🔴 **wrong** | `resolve_company`, `SecCompany`, `get_sec_documents` | **0.13.0 – 0.23.0** | A query the SEC did not resolve as an *identifier* — a company **name**, or a symbol that is not an SEC issuer (ETF, warrant, DW) — returned an arbitrary substring match on a **different company's** name, alphabetically first. You received that company's filings under the name you asked for. `CHINA` → `ASEAN CHINA INVESTMENT FUND L.P.`; `ปตท` (PTT) → `กองทุนสำรองเลี้ยงชีพพนักงานบริษัท ปตท.` (the PTT employees' provident fund) | **0.24.0** |
| 2 | 🔴 wrong | `parse_dmy_date`, `parse_year` | 0.13.0 – 0.20.0 | Buddhist-era input returned a date **543 years in the future** (`30/06/2568` → `2568-06-30`) | 0.21.0 |
| 3 | 🟠 missing | SEC listings, `lang="th"` | 0.13.0 – 0.20.0 | **Every** Thai-language listing returned `[]` — indistinguishable from "this issuer filed nothing" | 0.21.0 |
| 4 | 🟠 missing | SEC listings | 0.13.0 – 0.21.0 | A page could lose **every** row to a missing download link and still return `[]`, raising nothing | 0.22.0 |
| 5 | 🟠 missing | SEC listings | 0.13.0 – 0.21.0 | Two of five download-URL shapes were unrecognised, so Key Financial Ratio rows vanished (CPALL: 13 of 15) | 0.22.0 |
| 6 | 🟠 missing | SEC listings, Thai 56-1/56-2 | 0.21.0 | `receive_date` was `None` — for an annual report, the only filing timestamp the model exposes | 0.22.0 |
| 7 | 🟠 missing | `download_all`, `download_sec_documents` | 0.13.0 – 0.21.0 | Failed downloads were dropped from the result, so a **partial batch was shaped exactly like a complete one** | 0.22.0 |
| 8 | 🟠 missing | SEC listings | 0.13.0 – 0.22.0 | The listing never checked the HTTP status, so an error page parsed to zero rows and returned `[]` | 0.22.1 |
| 9 | 🟠 missing | SEC listings | 0.13.0 – 0.22.0 | A broken "display all results" page deleted its **whole section**, inline rows included | 0.22.1 |
| 10 | 🟠 missing | `download_sec_document(s)` | 0.13.0 – 0.22.0 | A fifth download shape was unrecognised, so pre-2014 filings were unreachable | 0.22.1 |
| 11 | 🟠 missing | SEC listings, 56-1/56-2 | 0.13.0 – 0.22.1 | Sections truncated **even with `follow_view_more=True`** (CPALL th 56-1: 11 of 23; PTT 56-2: 10 of 15, both languages) | 0.22.2 |
| 12 | 🟠 missing | `get_sec_documents` with several categories | 0.13.0 – 0.22.2 | One failing report code **discarded the documents every other code had parsed** | 0.23.0 |
| 13 | 🟠 missing | ~23 JSON call sites across SET, TFEX, SEC, ThaiBMA | **≤ 0.23.0** | `fetch_json` never checked the HTTP status. Where the response model tolerated an empty payload, an HTTP error or error page validated into a **successful-looking empty result** — e.g. `get_index_info_list` returned `[]` on HTTP 503 | **0.24.0** |
| 14 | 🟠 missing | `fetch_history_raw` (ThaiBMA) | **0.17.0 – 0.23.0** | Years ThaiBMA does not serve answer `200 + []`; this method skipped the availability clamp, so those years vanished silently | **0.24.0** |
| 15 | 🟠 missing | `SecDocumentList`, `DownloadResult` | 0.22.0 – 0.23.0 | `sorted()`, slicing, `list()` and comprehensions returned a plain `list`, dropping `.accounting` / `.failed` | **0.24.0** |
| 16 | 🟠 missing | SEC listings | 0.22.1 – 0.23.0 | A section that fell back to truncated rows left `has_losses` **`False`** — the flag callers branch on reported "clean" | **0.24.0** |

**What to do**

1. **Re-fetch anything you persisted with an affected version.** The stored data cannot be repaired
   in place, because the defects produced valid-looking output.
2. **For row 1, verify identity, not just completeness.** Compare the stored `company_name` — on
   the `CompanyMatch` you resolved, or on any `SecDocument` in a stored listing — against the
   issuer you intended. Or re-resolve by **ticker** under 0.24.0 and check that `unique_id` matches
   what you stored:

   ```python
   resolved = await resolve_company("CPALL")          # a ticker: the site flags it, so it is safe
   assert resolved.unique_id == stored.unique_id      # mismatch => the stored records are another
                                                      # company's; re-fetch under 0.24.0
   ```

   It is the only row where re-fetching without checking leaves you holding plausible, wrong
   records.
3. **After upgrading, branch on the signals** rather than on the absence of an exception:
   `docs.accounting.has_losses`, `.failed_codes`, `.degraded_sections`, `result.is_complete`.
   Since 0.23.0 a partial failure does **not** raise.

### Breaking

#### `SecDocumentList` and `DownloadResult` are Pydantic models, not `list` subclasses (issue #134)

Both carried their completeness information as **instance attributes on a `list` subclass**, so
every operation that builds a *new* list — slicing, `sorted()`, `list()`, `+`, a comprehension —
returned a plain `list` without them. Six of eight ordinary operations dropped the evidence, in
silence. 0.23.0 made it sharper by recording *which report code failed* there, so `sorted(docs, …)`
discarded that too.

The information is now a **field**, which means it also survives `model_dump()`, JSON, and every
boundary a pipeline or an agent puts the result through. That last part is the point: function
calling hands back JSON, so a signal that is not serialized does not exist at the tool boundary.

```python
# before — 0.23.0
docs = await get_sec_documents("CPALL")
recent = sorted(docs, key=lambda d: d.year or 0)   # a plain list; .accounting is GONE
files = await sec.download_all(docs)
for f in sorted(files, key=lambda f: f.size):      # a plain list; .failed is GONE
    ...

# after — 0.24.0
docs = await get_sec_documents("CPALL")
recent = sorted(docs.documents, key=lambda d: d.year or 0)   # sort the field
docs.accounting.has_losses                                   # read it off the object
docs[:5].accounting                                          # or off a slice — it is carried

files = await sec.download_all(docs)
for f in sorted(files.files, key=lambda f: f.size):
    ...
if not files.is_complete:
    print([f.target for f in files.failed])
```

What is **kept**, so ordinary use is unchanged: `len()`, `bool()`, iteration, integer indexing,
`in`, `filter()`, `completeness()`, `summary()`, `repr()`, `categories()`, `available_years()`,
`years_by_category()`, `is_complete`. **Slicing returns a model**, never a bare list.

Two details worth stating explicitly, because neither is guessable:

- **A slice carries the accounting of the whole source call, not of the slice.** `docs[0:0]` still
  reports the two rows the *listing* lost. This is deliberate and is the rule `filter()` already
  followed — narrowing a result must never hide a loss from exactly the caller who narrowed it.
- **`sorted(docs)` and `list(docs)` still return plain lists**, because iteration is kept. Removing
  iteration would break every consumer for no gain, so this edge is documented rather than closed.

##### ⚠️ `isinstance(x, list)` is now `False` — and it fails *silently*

Every other break here raises. This one takes the other branch:

```python
if isinstance(docs, list):      # was True, is now False
    save(docs)                  # ...so this silently stops running
else:
    save([docs])                # ...and a list-of-one-listing is written instead
```

Nothing warns. Grep for `isinstance(..., list)`, `type(x) is list` and any `list`-typed signature
that receives one of these, and switch to `docs.documents` / `files.files`. `dict(docs)` also
stops working, but loudly — use `docs.model_dump()`.

#### `resolve_company` raises instead of guessing (new `AmbiguousCompanyError`)

When several issuers matched and the site flagged none as *the* match, `resolve_company` returned
`matches[0]`. The autocomplete does substring matching over company **names** and returns them
**alphabetically, not by relevance**, so the first row is arbitrary — and when the query is not an
SEC-registered issuer at all, *every* candidate is unrelated. Live-probed 2026-09-20:

| query | what it is | candidates | what 0.23.0 returned |
|---|---|---|---|
| `CHINA` | a SET **ETF** — no SEC issuer exists | 60, none flagged | `ASEAN CHINA INVESTMENT FUND L.P.` |
| `UBOT` | also an ETF | 13, none flagged | `KUBOTA AYUTTHAYA (HUAHENGLEE) COMPANY LIMITED` |
| `ปตท` (PTT) | a Thai name fragment | 17, none flagged | `กองทุนสำรองเลี้ยงชีพพนักงานบริษัท ปตท.` (the PTT employees' provident fund) — while the real issuer `บริษัท ปตท. จำกัด (มหาชน)` sat **fifth in the same list** |

Every downstream listing and download then attached that company's filings to the requested name.
This release is about incompleteness that never reaches the return value, and a confident wrong
answer is its sharpest form.

`AmbiguousCompanyError` is a **`ValueError`**, not a `FetchError`, for the same reason
`CompanyNotFoundError` is: the request succeeded, and retrying returns the same candidates forever.
It carries `.candidates`, so recovering does not mean re-running the search:

```python
try:
    docs = await get_sec_documents(query)
except AmbiguousCompanyError as exc:
    for candidate in exc.candidates:            # CompanyMatch objects
        print(candidate.unique_id, candidate.company_name)
```

Rate over the sampled domain: **2 of 156** symbols spanning all nine `securityType` codes, and
**0 of 156** ever returned more than one flagged row — which is what makes "no primary" a safe
trigger rather than a tie-break.

Also verified, and worth knowing because the natural reading is wrong: `CompanyMatch.is_primary`
does **not** mean "the best match". It means *the site resolved your query as an identifier*. A
ticker flags (case-insensitively), the `uniqueIDReference` flags, and a **name never does — not
even the exact full legal name**.

#### A **single** unflagged candidate is ambiguous too — new `allow_name_match`

`resolve_company` returned a lone candidate whose `Flag` was `False`, reasoning that one candidate
leaves nothing to be ambiguous *between*. That is true of the candidates and false of the question.
An unflagged row means the site did **not** resolve the query as an *identifier*, so the row is a
substring match on a company **name** — which is:

- exactly right when the caller typed a name (`CP ALL PUBLIC COMPANY LIMITED`), and
- an unrelated company when they typed a ticker the SEC does not know — the `UBOT` → `KUBOTA`
  failure above, with one candidate instead of thirteen.

The library cannot distinguish those without a heuristic, so the caller declares intent:

```python
await get_sec_documents("CPALL")                                    # ticker: flagged, resolves
await get_sec_documents("CP ALL PUBLIC COMPANY LIMITED",
                        allow_name_match=True)                      # name: never flags
await resolve_company("UBOT")                                       # raises — not an SEC issuer
```

The error is `AmbiguousCompanyError` (same type as the multi-candidate case, since the recovery is
identical), it **carries the single candidate on `.candidates`** so an agent can inspect and decide
without a second request, and its message names the flag. `allow_name_match` affects **only** the
single-candidate case — several unflagged candidates stay ambiguous whatever was intended.

Added as a keyword-only parameter on `resolve_company`, `get_sec_documents` and `SecCompany`;
`search_companies` is unchanged, since it resolves nothing.

> **On the evidence, plainly:** of 156 sampled symbols spanning all nine `securityType` codes,
> exactly **one** hit this case — and that probe recorded aggregates only, so which symbol it was
> and whether it was wrong cannot be recovered. Name-shaped queries were 3/3 correct. What
> justifies a breaking default here is the **cost of being wrong** — an entire issuer's filings
> attached to the wrong company — not a measured frequency.

#### `SecCompany.resolve()` raises `CompanyNotFoundError`, not `SymbolNotFoundError`

The identical condition — the search ran and matched no issuer — was already a
`CompanyNotFoundError` through `get_sec_documents`, so `except FetchError` caught it through one
entry point and not the other, for the same input. `SymbolNotFoundError` is a `FetchError`
subclass; this is an input error. (`settfex.services.sec.sec` therefore no longer re-exports
`SymbolNotFoundError`; import it from `settfex.exceptions`.)

#### Six response fields are now required (minor)

`IndexListResponse.indices`, `IndexInfoListResponse.index_industry_sectors`,
`ConsensusOverallResponse.overall` and the four `AnalystConsensus` aggregates no longer default to
empty. **Required is not non-empty** — `{"overall": []}` still validates; only a *missing* key
fails — so no documented tolerance is lost. An envelope whose only field defaults to `[]` validates
any JSON object, an error payload included, into a successful-looking empty result.

This breaks code that **constructs** these models by hand without those fields; it does not change
what any live payload does. Confirmed across the whole input domain before shipping: the consensus
aggregates are present for covered *and* uncovered symbols, an unknown symbol 500s before
validation is reached, and `overall` is present in all four cases (covered, uncovered, unknown,
whole-market).

### Changed

#### Every exception-behaviour change in one table

| # | Where | Was | Now | Why it mattered |
|---|---|---|---|---|
| 1 | `ResponseParseError` | a bare `ValueError` | also a `ParseError` → `FetchError` | the library's **most common** real failure was outside the family every service tells you to catch; **49 of 165** cells |
| 2 | `validate_or_raise` / `validate_list_or_raise` | re-raised pydantic's `ValidationError` | wrap in `ResponseParseError`, original on `__cause__` | a 200 carrying an error page arrived as "validation failed"; **42 cells** |
| 3 | `AsyncDataFetcher.fetch_json` | never read the status | non-2xx → `HTTPStatusError` | ~23 call sites, none checking; an HTTP 503 arrived as "validation failed". Parsing sits **outside** the retry loop, so a parse failure is still never retried |
| 4 | 8 response-shape checks | bare `ValueError` | `ResponseParseError` | they are parse failures; additive, since it *is* a `ValueError` |
| 5 | `get_stock_info` on a non-object payload | `AttributeError` from a DEBUG log line | `ResponseParseError` | a crash is not an error contract |
| 6 | SET index directory / holiday calendar | an empty result | `ResponseParseError` | an empty holiday calendar makes `is_holiday()` `False` for every date — silently asserting the market never closes |
| 7 | the six envelope fields above | optional, defaulted | required | an error payload validated into an empty success |
| 8 | `get_sec_documents`, unresolvable issuer | `[]` | `CompanyNotFoundError` (`ValueError`) | "no such issuer" and "the lookup broke" were the same answer, so a backfill recorded the window as covered either way |
| 9 | `SecCompany.resolve()`, not found | `SymbolNotFoundError` (a `FetchError`) | `CompanyNotFoundError` (`ValueError`) | the same condition was an input error through one entry point and a transport error through the other |
| 10 | `resolve_company`, several candidates, none flagged | returned `matches[0]` | `AmbiguousCompanyError` with `.candidates` | a confident wrong company |
| 10b | `resolve_company`, **one** candidate, not flagged | returned it | `AmbiguousCompanyError` with that one candidate, unless `allow_name_match=True` | the site did not resolve the query as an identifier, so it is a name substring hit |
| 11 | `fetch_history_raw`, no year served | `[]` | `FetchError` | indistinguishable from a span that genuinely holds no rows |
| 12 | ThaiBMA availability, both halves down | raised one cause, **dropped the other** | raises the first, other as a PEP 678 note | one endpoint fixed while the other was equally broken |

Deliberately untouched: **user-input** errors. Symbols, dates and languages still raise
`InvalidSymbolError` / `InvalidDateError` / `InvalidLanguageError`, and a user-built `FetcherConfig`
still raises pydantic's `ValidationError` — none of those pass through the response helpers, so the
split is structural rather than maintained by hand.

#### `fetch_history_raw` no longer bypasses the availability clamp

It went straight to `range(start.year, end.year + 1)` and never called `_select_years`. Because the
per-year endpoints answer a year they do not serve with **HTTP 200 and an empty list**, a 1995–1999
span returned only the 1999 rows: no exception, no warning, and nothing in the return value to say
four years were dropped — precisely the case `availability.py` exists to prevent, bypassed by the
one method that skipped it. A bare `list` has nowhere to carry an accounting, so the severity
splits: a **partial** gap warns and names `fetch_history()` as where the gap *is* readable; a
**total** one raises. Opt out with `check_availability=False`.

### Added

- **`ListingAccounting.degraded_sections`** — a `DegradedSection` (category, url, reason,
  status_code, error_type) per section that fell back to its truncated inline rows because its
  "display all results" page failed, and **it sets `has_losses`**. 0.22.1 made that fallback
  correct; the fallback was still announced only in a log line, so the one flag callers branch on
  reported a clean listing while a section was knowingly short. Live on the very first sweep: the
  Thai `fs-kf` page has answered HTTP 500 since at least 2026-09-20 (an upstream bug), and CPALL
  `lang="th"` now reports `has_losses=True`, `degraded_sections=[('key_financial_ratio', 500)]` and
  `completeness()` of `(10, 15)` where it previously looked clean.

- **`YieldCurveHistory.to_dataframe()` carries its gaps in `df.attrs`** — `missing_years`,
  `unavailable_years`, `kind`, `start_date`, `end_date`, in both layouts. A DataFrame is where this
  history usually *leaves* settfex, and a frame silently missing a year looks exactly like a frame
  whose year had no data. `df.attrs` survives copy, column selection and `head()` on both pandas
  majors, which is why the analyst-consensus frames already use it.

- **`tests/services/test_fault_matrix.py`** — 33 entry points × 5 faults (`500+html`, `200+html`,
  `200+{}`, `200+[]`, `503+json`), plus rows asserting the signal survives `model_dump()`, a JSON
  round trip, slicing, `filter()` and `repr()`. Its rule is in the module docstring because it was
  learned the hard way: **inject at `AsyncDataFetcher.fetch`, the lowest layer, never by mocking
  the code under test.** An earlier sweep mocked `fetch_json` and produced artifacts —
  `JSONDecodeError` where the real wrapper raises `ResponseParseError` — that would have been
  reported as findings.

- **A regression test that the SET holiday 401/403/429 retry is unaffected by change 3.** It
  provably is — `_fetch_with_retry` calls `fetch()` and reads `status_code` itself, never
  `fetch_json` — but "provably" is the kind of claim that deserves a test rather than a comment,
  because the next person to touch `fetch_json` will not re-derive it.

### Migration

1. **Grep for `isinstance(..., list)` and `list`-typed parameters** that receive a
   `SecDocumentList` or `DownloadResult`. This is the only change here that fails silently.
2. **Sort and derive from the field**: `sorted(docs.documents, …)`, `list(files.files)`.
   Reading `.accounting` / `.failed` off the returned object keeps working and is still the
   recommended habit.
3. **`except FetchError` now catches more, not less** — response-parse failures joined the family
   rather than leaving it. If you relied on a `ValidationError` escaping, it is on `__cause__`.
4. **Add `except AmbiguousCompanyError`** where you resolve issuers from free text or from symbols
   that may not be SEC issuers (ETFs, warrants, DWs). It is a `ValueError`, so a bare
   `except FetchError: retry` will *not* catch it — which is the point.
5. **`SymbolNotFoundError` from `SecCompany.resolve()` becomes `CompanyNotFoundError`.** If you
   imported it from `settfex.services.sec.sec`, that incidental re-export is gone — import from
   **`settfex.exceptions`**, which is where every exception in this library is exported from:

   ```python
   from settfex.exceptions import AmbiguousCompanyError, CompanyNotFoundError   # both live here
   ```

   Note this crosses the family boundary: `SymbolNotFoundError` is a `FetchError`,
   `CompanyNotFoundError` is a `ValueError`. A handler that caught the SEC "not found" case via
   `except FetchError` will stop catching it — deliberately, since retrying never helps. The
   library still has **two** "not found" taxonomies (SET 404 → `SymbolNotFoundError`, SEC →
   `CompanyNotFoundError`); unifying them behind a shared base is tracked on #135 for pre-1.0.
6. **If you construct** `IndexListResponse`, `IndexInfoListResponse`, `ConsensusOverallResponse` or
   `AnalystConsensus` by hand, supply the now-required fields (an empty list is fine).
7. **If you look up issuers by company NAME, pass `allow_name_match=True`.** A name never flags, so
   a name lookup now raises `AmbiguousCompanyError` by default. Symbol lookups are unaffected — a
   real ticker flags — and every example in these docs uses a symbol, so nothing documented breaks.

## [0.23.0] - 2026-09-20

### Fixed

- **One failing report code discarded the successfully parsed documents of every other code**
  (issue #132). `fetch_documents` defaults to all five categories, which collapse to three
  `ddlReportType` codes run through `asyncio.gather` **without** `return_exceptions=True` — so the
  first exception propagated before the line that collects the results was ever reached, and a
  total loss in the `R562` search threw away the `FS` documents that had parsed perfectly well in
  the same call.

  The irony is worth stating, because it is the whole argument: 0.22.0 added
  `IncompleteListingError` so a caller could tell loss from emptiness, and this `gather` discarded
  the evidence of what *did* parse at the exact moment of raising it.

  The rule is the one this module already uses twice — **a partial loss reports, a total loss
  raises**: one code failing keeps its siblings' documents, records a `CodeFailure` and warns;
  every code failing re-raises the first cause with its type and traceback intact. Anything that is
  **not** a `FetchError` propagates untouched — a bug in settfex must not be laundered into an
  accounting row, where it would be buried in a field most callers never read.

  Deliberately **not** an `ExceptionGroup`, despite requiring Python 3.11+: `except FetchError`
  does not catch one, so it would silently break every existing handler. When every code fails the
  other causes ride along as **PEP 678 notes** on the raised one, so "the caller can always tell
  which code failed and why" holds even in the total-failure case — with no new type, no changed
  signature, and the traceback intact. "First" means first in **report-code order**, not first to
  fail in time: `gather` returns positionally, so two identical runs raise the same cause.

- **The same gather problem one level down**, on the "display all results" pages. 0.22.1 made a
  failing ViewMore *response* degrade; a transport exception in that gather still killed the whole
  call. It now degrades the same way: keep the section's truncated inline rows, warn, and let
  `completeness()` show the shortfall.

- **`IncompleteListingError` could not carry `unknown_sections`.** The field is inherited from
  `ParseError`, but the subclass's `__init__` never accepted it, so it was **always `[]`** — a
  field that looked answered and was not. A page can lose every row to a missing download link
  *and* carry a heading nobody recognises; that combination is now visible.

### Added

- **`HTTPStatusError(FetchError)`** with `url` and `report_code`. `FetchError.status_code` already
  distinguished a transport failure from an HTTP one; what was missing was somewhere for the two
  facts a caller otherwise had to scrape out of the message string. An archive recording "the R562
  search failed" should not have to parse prose to do it.

- **`ListingAccounting.failed_codes`** — a list of `CodeFailure` (`code`, `categories`, `error`,
  `error_type`, `status_code`, `url`), deliberately the same shape as `FailedDownload` from #128:
  one pattern for "what did not make it", whether it was a file or a whole search. `has_losses` is
  true when it is non-empty, because a search that never ran is the largest loss there is.

- **`RowTally.unlinked_hrefs`** — a capped sample of the hrefs behind `no_link`, the smaller half of
  issue #133. Every unknown download shape so far (`fsdl`, `viewdoc`, `capfin`) was found by a human
  looking at a dropped row's URL, and each time that meant re-parsing the page by hand. The sample
  is **diversity-first**: one href per distinct `(host, path)` before the cap of 20 is spent, so
  twenty instances of an already-known shape can never crowd out the single instance of a new one —
  which is precisely the row worth seeing. `no_link` remains the true total.

- **`SecDocumentList.__repr__`**, and a failed-codes block in `summary()`. A summary that lists only
  what arrived reads as success when an entire search is missing.

### Changed

- ⚠️ **Callers that relied on an exception to detect a partial failure must now check
  `has_losses` / `accounting.failed_codes`.** Before 0.23.0, one report code failing raised and took
  everything with it; now the call returns the documents that parsed. That is the point of the fix —
  but a `try/except FetchError` that treated "no exception" as "complete" will now see a partial
  result as a whole one. Every failed code is also logged at WARNING, which is the signal that
  cannot be lost.

### Documentation

- **Issue #134's scope now covers `SecDocumentList`, not only `DownloadResult`** — verified: 6 of 8
  ordinary list operations (slicing, `sorted()`, `list()`, concatenation, comprehensions) return a
  plain `list` and drop `.accounting` and `.reported_counts`; `copy.copy()` and `filter()` are the
  exceptions, and `filter()` only because 0.22.0 wired it through deliberately. This matters more
  now that `failed_codes` rides on that same attribute, which is why each failed code is *also*
  logged. Interim warning on the class and in the docs; the redesign is breaking and covers both
  types as one decision.


## [0.22.2] - 2026-09-20

### Fixed

- **56-1 and 56-2 sections truncated even with `follow_view_more=True`, because their
  "display all results" slugs were unmapped.** `_CATEGORY_FOR_VIEWMORE_SLUG` covered `fs-norm`,
  `fs-kf` and `fs-mda` — the three sections a single `FS` search returns — and nothing else. A
  56-1 or 56-2 section over the site's ~10-row inline cap therefore linked to its complete list
  through a slug the map did not recognise, and the link was skipped.

  0.22.0's own notes predicted this and said the shortfall WARNING would be what surfaced it. It
  was, from the other side of the API: a consumer read `completeness()` and reported 10 of 12 on a
  Thai 56-1. Both slugs were then **live-probed rather than guessed** (CPALL / PTT / SCB × th / en,
  2026-09-20), which is how the second one was found at all.

  The gap was larger than first reported, and not Thai-only. Over a 2000–2026 window:

  | Listing | Before | After |
  |---|---|---|
  | CPALL 56-1 `th` | 11 of 23 | **23 of 23** |
  | PTT 56-1 `th` | 11 of 25 | **25 of 25** |
  | PTT 56-2 `th` | 10 of 15 | **15 of 15** |
  | PTT 56-2 `en` | 10 of 15 | **15 of 15** |

  Note the `fs-` prefix is the site's own and is **not** a category hint — `fs-r561` is served by
  the 56-1 search, not the FS one — so a mapping keyed on the prefix would be wrong.

  No API change: the mapping is module-private, and the public `SEC_VIEWMORE_SLUGS` constant (which
  has no caller, and so would not notice itself going stale) is updated to match, with a test
  pinning the two equal. The generated API surface is byte-identical to 0.22.1.


## [0.22.1] - 2026-09-20

### Fixed

- **The SEC listing path never checked the HTTP status, so an error page came back as an empty
  list** (issue #131). `_run_search` returned `post_resp.text` without ever reading
  `status_code`, so a failed request parsed to zero rows and was returned as `[]` with
  `has_losses == False` — indistinguishable from an issuer that genuinely filed nothing. Worse
  than a parse bug, because it is *intermittent*: the same query succeeds an hour later, so a
  backfill records the window as covered and nothing ever marks the gap. Evidenced by a real
  **HTTP 505** captured from the listing host on 2026-09-20 (committed as
  `idisc_505_error_page.html`).

  settfex already had the answer everywhere else — `raise_for_status` at ~25 call sites across SET
  and ThaiBMA, and an explicit check in `download.py`. `financial_report.py` was the one module
  that did neither. Two rules now, because a status code cannot see everything:

  - **non-2xx → `FetchError`**, naming the status, the report code and the URL;
  - **a 2xx body that is no listing page at all → `ParseError`**. The rule is the weakest one that
    separates the populations (no result table *and* no section heading), because the case that
    must never trip it is a **genuinely empty listing**. Verified against every page this repo
    holds, including the one whose section is genuinely empty.

  **Behavior change:** these entry points now raise where they previously returned `[]`. Both are
  `FetchError` subclasses and both were already documented outcomes of the listing call, so an
  existing `except FetchError` already covers them.

- **A broken "display all results" page silently deleted its whole section** — found by the fix
  above, on the live site, the same day. A ViewMore page *replaces* its section's inline rows, and
  0.22.0 applied that replacement unconditionally: a failing page parsed to zero rows, superseded
  the tally, and the section vanished with the inline rows included. The live Thai `fs-kf` page
  answered **HTTP 500 on every attempt** on 2026-09-20 while the other five slug/language pairs
  answered 200, so a Thai listing was losing its entire Key Financial Ratio section in silence.

  An unusable ViewMore page is now **degraded, not raised**: the truncated inline rows are kept —
  they are the real answer `follow_view_more=False` would have given — a WARNING names the page
  and its status, and the shortfall shows through `completeness()`. Raising would cost the caller
  the whole listing over one section. A CPALL Thai listing that returned 167 documents with a
  silent hole now returns 177 with `key_financial_ratio: (10, 15)` stated in the result.

- **A fifth download-link shape was unrecognised, so the oldest filings were unreachable**
  (issue #133). `capital.sec.or.th/…/get_zip_all_public_page.php` carries pre-2014 `.DOC`/`.XLS`
  filings — the history that cannot be re-derived from anywhere else. 0.22.0 counted those rows as
  `no_link` and warned (that is #127's mechanism working, and it is how the shape was reported),
  but could not reach the data.

  It is an **indirection**, so recognising the URL is necessary and not sufficient: it answers a
  2 KB HTML page whose entire body is a JavaScript redirect to a server-minted zip.
  `classify_download_href` now returns it as `capfin:<comp_id>-<year>-<period>-<lang>`, and
  `download()` resolves the redirect (one extra request) and returns the real archive — 334 KB
  across four members, verified live. Three properties the code respects: the target is **minted
  per request** (so `file_url` stays the stable indirection URL and the `/tmp/…` one is never
  stored), it is **per-language** (the Thai request mints a different archive), and the pattern is
  strict with a live off-host check rather than a decorative one.

### Documentation

- **`DownloadResult` loses `.failed` when you derive a new list** (issue #134). Slicing,
  `sorted()`, `list()`, concatenation and comprehensions all return a plain `list` without
  `.failed`, `.requested` or `.is_complete`, because that is what the `list` methods construct;
  `copy.copy()` is the exception. So `for f in sorted(result)` quietly gives up the failure report
  that #128 added. Documented on the class and in the service docs for now — removing the edge is
  a breaking change and is tracked separately.

- **The old-format archives are MEMBER-STABLE, not byte-stable.** Re-fetching the same filing
  legitimately yields different container bytes — 12 bytes of 334,498, the Info-ZIP pack timestamp
  — while every member payload is byte-identical. **Judge integrity per member; the container
  sha256 is not an identity for this shape.** An archive keyed on the container hash will see a
  re-fetch as a new or corrupted object.


## [0.22.0] - 2026-09-20

### Fixed

- **A SEC listing could lose every row and still return `[]` with nothing raised** (issue #127 P1).
  `ParseError` was gated on `unknown_sections` being non-empty, which the "row has no download
  link" path never touches — so a page reporting 10 records across three sections returned an empty
  list, raised nothing, and logged only at DEBUG. Same class as #123: absence of output was
  indistinguishable from absence of input.

  The fix is an accounting identity at the parser boundary, and it turned on a distinction that did
  not exist: the single `no_href` counter conflated a `ไม่พบข้อมูล`/`Data not found` **placeholder**
  (the site saying the section is empty), a "display all results" **ViewMore navigation row** (how
  a long section truncates — 24% of live sections do), and a **real data row whose link is gone**.
  Only the third is a defect. Separated, it is **0 on every real page captured**, which is what
  lets it be escalated without making ordinary truncation an error.

  A **total** loss now raises `IncompleteListingError` (a `ParseError` subclass, so
  `except ParseError` / `except FetchError` keep working), scoped to the categories the caller
  asked for. A **partial** loss warns and is carried in the return value — raising there would turn
  one bad row in a long listing into no listing at all.

- **Two of SEC's four download-URL shapes were dropping live Key Financial Ratio filings** — found *by*
  the loss accounting above, on its first live run, and worth stating plainly because it
  contradicts the reporting issue's own evidence. That issue scanned 39 captured pages, found
  **zero** natural instances of a dropped row, and said P1 "has not been observed in the wild";
  its reproduction fixture had to be derived for that reason. The first live listing checked with
  the new `no_link` counter found two: CPALL's 2026 Q1 and Q2 KFR rows link through
  `/public/idisc/Views/FinancialStatementDownload?query=<opaque blob>`, a shape
  `classify_download_href` did not recognise, so both rows fell through to "not a download link"
  and disappeared. The URL answers `application/zip` with a 134 KB package of the real PDFs
  (verified live 2026-09-20), so these were recoverable documents, not a cosmetic gap.

  Mapping that one and widening the probe surfaced a **fourth** shape on the same section:
  CPALL's 2018 and 2019 KFR rows link through `/public/idisc/views/viewdoc?…&TransId=&FileSeq=`,
  which answers `application/.tif` — a 36 KB scan of the original filing. Old filings use old URL
  shapes, so only a wide window reaches them; a narrow recent window passed clean while those two
  rows were being dropped. Both are mapped now (`file_id="fsdl:<blob>"` / `"viewdoc:<id>-<n>"`,
  `file_kind=None` — neither URL states a type). After the fix a CPALL 2015–2026 listing returns
  **177 documents with `completeness()` exact in all five categories**; `key_financial_ratio` had
  been `(13, 15)`.

  The allowlist is deliberately *not* generalised to "any /public/idisc/ link with a query": the
  "display all results" ViewMore link has exactly that shape and would become a phantom filing in
  every truncated section. A captured corpus can only show what was captured; the loss accounting
  and the live probe are what will surface the next shape.

- **Thai 56-1/56-2 listings dropped `receive_date` silently** (issue #127 P4). `_HEADER_FIELD_MAP`
  mapped the English `Receive Date` and had no Thai key, so a Thai annual-report listing returned
  `receive_date=None` — the only filing timestamp the model exposes for those forms. 11 dates lost
  across 2 issuers × 2 forms. 0.21.0 recorded the gap as deliberate because the Thai spelling had
  never been observed and a guessed header is worse than a missing one; it has now been observed
  (`วันที่ได้รับข้อมูล`, in the same column position as the English header) and is mapped. Era
  handling already worked, so `12/03/2569` → `2026-03-12`, exactly what the English page yields.

- **`download_all` dropped its failures from the return value** (issue #128 P5). With
  `continue_on_error=True` (still the default) a failed item became `None` and was filtered out, so
  a partial batch was shaped exactly like a complete one and the difference existed only in a log
  line. It now returns a `DownloadResult`.

### Added

- **`SecDocumentList.accounting`** — a `ListingAccounting` model recording what the parser did with
  every row and column: `no_link` / `placeholders` / `navigation`, `unknown_rows`,
  `unknown_sections`, `unmapped_headers`, `unverifiable_sections` (a section whose heading carries
  no record-count marker, so completeness cannot be checked for it), and the same tally per
  category. Totals are **computed fields**, so the audit trail survives `model_dump()` into JSON or
  Parquet. It is the second of two cross-checks and deliberately not folded into the first:
  `completeness()` compares against **the site's** number, where a shortfall is usually truncation;
  this one is internal, where `no_link > 0` is always a loss.

- **`DownloadResult`** — a `list[DownloadedFile]` subclass (same trick as `SecDocumentList`, so
  `len()`, iteration, indexing and pass-through are unchanged) carrying `.failed`
  (`FailedDownload`: target, source document, error, error type), `.requested` and `.is_complete`.
  `DocumentDownloadService.download_all`, `download_sec_documents` and `SecCompany.download_all`
  return it. `continue_on_error=False` still propagates the first failure.

- **`IncompleteListingError`**, exported from `settfex.exceptions`.

- **A live SEC listing probe** (`tests/integration/test_live_endpoints.py`, run with
  `uv run pytest -m integration --no-cov`). The SEC service is the only one here whose payload is
  HTML rather than JSON, so a site change makes it return *fewer records* instead of failing —
  which no other probe can catch. It asserts the parser's own accounting (`no_link == 0`,
  `unmapped_headers == []`, `is_balanced`) in **both languages**, because the header map has a
  separate entry per language and one half can rot while the other works, and over **all five
  categories back to 2015**, because old filings use old download-URL shapes and a narrow recent
  window cannot see them. It is what found both download-shape losses above.

### Changed

- ⚠️ **Upgrade note — a SEC listing can now RAISE where it returned `[]`.** When a page's rows
  classify correctly and then *every* usable one is dropped for want of a download link,
  `get_sec_documents` / `fetch_documents` raise `IncompleteListingError` instead of returning an
  empty list. That is the point of the fix — the two were indistinguishable — but a caller that
  treated `[]` as "this issuer filed nothing" now needs to handle the exception. It subclasses
  `ParseError`, which subclasses `FetchError`, so an existing `except FetchError` already covers
  it. A **partial** loss still returns normally; see `accounting.no_link`.

- ⚠️ **Upgrade note — `download_all` and `download_sec_documents` now return `DownloadResult`,
  not `list[DownloadedFile]`.** It *is* a `list[DownloadedFile]` subclass, so `len()`, iteration,
  indexing, slicing and passing it on are unchanged and no runtime behaviour differs. Two things
  do: an explicit `-> list[DownloadedFile]` annotation on your own wrapper is now narrower than
  what it returns, and `type(result) is list` is `False` (`isinstance` is still `True`).

- **The SEC listing summary is derived from the accounting, not from `len(docs)`** (issue #127 P2
  and P3). `Listed 0 SEC document(s)` used to be the same sentence at the same level as a complete
  success, although `reported` — the number that contradicts it — was already in scope three lines
  above. `fetch_documents` now runs `completeness()` itself (P3: it had **no caller anywhere in the
  package**) and picks the level from the result: a lossy parse warns; a shortfall with
  `follow_view_more=True` warns, because the ViewMore page should have returned the section in full
  and nothing is left to explain the gap; a shortfall with `follow_view_more=False` stays at INFO,
  because that truncation is what the caller asked for.

- **An unmapped column is reported, never raised.** Headers in a section that is actually read are
  checked against the field map and an explicit 5-entry ignore-list; anything else is named on
  `accounting.unmapped_headers` and warned about. It does not raise: a column the site adds is
  "more than we model", not lost data, and failing a listing over it would turn a cosmetic change
  into an outage. (The reporting issue measured "100% of sections carry an unmapped header", but
  that counts the revision-tracking sections, whose rows are skipped before a cell is read.
  Restricted to sections that are read, the corpus serves six, five of which have no model field
  and the sixth of which was the `receive_date` loss above.)

- `_map_rows` takes a keyword-only `wanted=` (default: all categories) so the escalation is scoped
  to what was requested — a single `FS` search returns three sections, and PR #125 applied the same
  principle to `completeness()`.


## [0.21.0] - 2026-09-19

### Fixed

- **SEC document listings returned NOTHING for `lang="th"` — silently** (issue #123).
  `category_for_section` classified result-section headings with English substring probes only, so
  every Thai heading returned `None` and `row_to_document` dropped the row at its first statement:
  no exception, no warning, not even a DEBUG line. An empty list is also the correct answer for an
  issuer that filed nothing, so **a caller could not tell the two apart** — an agent reports "no
  Thai filings" with confidence, a bulk archiver completes a Thai backfill having captured zero
  documents. Verified against five issuer-pairs (PTT ×2 windows, ADVANC, SCB, MOTHER): 27/10/10/9/7
  documents lost per pair, 0 parsed from 31/12/12/11/10 data rows.

  Classification and `_HEADER_FIELD_MAP` are now bilingual, the Thai half an exact **mirror** of
  the English half, so the same query in either language yields the same documents. Two traps are
  pinned by tests: the Thai heading for statements *being revised*
  (`งบการเงินที่อยู่ระหว่างการแก้ไข`) **contains** the one for financial statements (`งบการเงิน`),
  so the skip tokens must be tested first; and `รายละเอียด` is one Thai word for three English
  headers (Details/Link/Description) appearing **twice in one header row**, which is correct
  precisely because all three are unmapped.

- **Buddhist-era years and Thai numerals in SEC cells.** `parse_year` and `parse_dmy_date` now
  convert `2568` → `2025` and `30/06/2568` → `2025-06-30`, and normalize `๒๕๖๘`, keyed on the
  **value's magnitude** (`>= 2400`) rather than on `lang` — the English pages carry Thai cell
  values too. This was masked by the bug above: Thai rows died before their cells were read, so
  fixing the header map alone would have replaced an empty list with silent `2568 → 2568 CE`
  corruption. `parse_int` is deliberately left pure. `๓๐/๐๖/๒๕๖๙` also parses now; it returned
  `None` before, because `\d` is Unicode-aware but `strptime` is not.

### Changed

- **SEC listings can now raise where they returned an empty list.** A results page carrying data
  rows of which **none** can be classified raises `ParseError` (a `FetchError` subclass, so
  `except FetchError` still catches it) instead of returning `[]`. Pages with no rows, and pages
  whose rows are all skipped by design, are unaffected — the check keys on unrecognised section
  headings, not on emptiness, so "this issuer filed nothing" stays quiet.
- **`parse_dmy_date` returns a different value for Buddhist-era input.** `"30/06/2568"` gave
  `date(2568, 6, 30)` — a date 543 years in the future — and now gives `date(2025, 6, 30)`. If you
  call this public helper directly and were compensating for the old behaviour downstream, remove
  that compensation.
- **`lang` selects the DOCUMENT language, not just the page's.** The Thai and English SEC listings
  link to **different files** for the same filing: every MD&A pdf and most financial-statement zips
  exist in a Thai and an English edition with distinct `file_url`/`file_id`, while IPOS-hosted rows
  are shared. Switching an archiver to `lang="th"` therefore downloads different artifacts — usually
  the point, but it means `file_url` is not comparable across languages. `category`, `year` and
  `as_of` are.

### Added

- **`ParseError`** (a `FetchError` subclass, so `except FetchError` keeps working): raised when a
  results page carries data rows and none can be classified, naming the unrecognised headings.
  Pages with no rows, or whose rows are all skipped by design, still return `[]` and never raise —
  the check keys on unrecognised headings, not on emptiness.
- **`SecDocumentList.reported_counts` and `completeness()`**: the per-section record count the page
  states about itself, in both marker forms, which settfex previously deleted in five places. It is
  the cross-check that caught #123 — a section reporting 27 records and yielding 0 documents is the
  shape of a bug. Counts cover **only the categories you requested**: a single `FS` search returns
  the financial-statement, Key Financial Ratio and MD&A sections together, so reporting all three
  when you asked for one would show a shortfall for sections you deliberately filtered out — noise
  in the one primitive meant to make a real shortfall visible. Carried across `filter()`, narrowed
  by category. A shortfall is still not automatically an error: a section truncated behind a "view
  more" link legitimately reports more than it returns.
- `settfex.services.sec.utils`: `parse_year`, `split_section_count`, `normalize_thai_digits`,
  `to_christian_year`.
- A `debug` breadcrumb per results page — rows parsed / mapped / skipped / no download link /
  unrecognised. There was previously nothing between "fetched N bytes" and `Listed 0 SEC
  document(s)` at INFO, wording identical to a successful 40-document listing.

### Security

- **The session cache directory is now created `0700`, and a loose default one is tightened in
  place** (`settfex/utils/session_cache.py`). `diskcache` reads cached values back with pickle, so
  write access to the cache directory is code execution in the calling process
  (CVE-2025-69872 / PYSEC-2026-2447, which has **no fixed release** — upstream's last release was
  2023). The cached cookies are credentials besides. A directory passed as `cache_dir` is created
  `0700` when new, but an existing group/other-writable one is **reported, not changed**: a shared
  cache may be deliberate, and silently breaking that layout would be worse than the warning.
  Windows is skipped (POSIX mode bits do not express this), and no permission failure can break
  cache construction. Covered by the first tests this module has ever had
  (`tests/utils/test_session_cache.py`); coverage 87.19% → 87.59%.

### Internal

- **ruff 0.16.5 → 0.16.8** (dev group). The hand-applied 2-place bump — Dependabot
  server-side-ignores ruff (PR #88) — with the `.pre-commit-config.yaml` rev moved in lockstep.
  The lock diff moved only ruff (no dependency closure); `ruff check .` and `ruff format --check .`
  both reported **zero findings and zero reformats**, and 0.16.6/0.16.7/0.16.8 carry no
  formatter-default change touching Markdown, so `extend-exclude = ["*.md"]` is unaffected.
- **uv 0.11.33 → 0.12.17** across all seven `astral-sh/setup-uv` `version:` inputs (`ci.yml` ×2,
  `release.yml` ×2, `security.yml` ×2, `dependency-drift.yml` ×1) — the first move of this pin since
  it was introduced, and Dependabot cannot propose it (it bumps action refs, never action inputs).
  uv 0.12 is a **breaking** minor line: PEP 625 sdist formats and some wheel entry points are now
  rejected, *including when referenced by an existing lockfile*. Validated by running every uv
  command CI runs, under 0.12.17, against the real tree before flipping the pin — `lock --check`
  (the lock is accepted **unchanged**, no format migration), `sync --group dev --frozen`, `ruff
  check`, `ruff format --check`, `mypy settfex/`, `pytest` (946 passed, 87.19%), `python install`
  for 3.11/3.12/3.13, `bandit`, `pip-audit`, and the release path `uv run python -m build` with the
  `py.typed` wheel assertion. The unit suite alone would not have covered the release path, which is
  the one that builds the published artifact.
- **CI now runs pre-commit** (`.github/workflows/pre-commit.yml`). The hooks had never been a
  gate — `ci.yml` calls ruff/mypy/pytest directly, so `trailing-whitespace`, `end-of-file-fixer`,
  `check-yaml`/`check-toml`, the merge-conflict and private-key checks only ever saw files a
  developer happened to stage. That is how eight files drifted. The job runs the **full** hook set
  on `--all-files`, so "pre-commit passes locally" and "CI is green" mean the same thing, with
  `--show-diff-on-failure` so the log shows the fix; it deliberately carries **no paths filter**,
  because whitespace in a `.md` file is precisely what `ci.yml`'s filter skips. pre-commit itself
  comes from the dev group, so CI runs the locked version. This is the eighth `setup-uv` step and
  is pinned at 0.12.17 with the rest.
- `.pre-commit-config.yaml` uses the hook id **`ruff-check`** instead of `ruff`. The bare `ruff`
  id is a legacy alias upstream — it still works and still runs `ruff check`, but it announced
  itself as `ruff (legacy alias)` in every run, including the new CI job's log. Verified the id
  resolves at `rev: v0.16.8`; the hook now prints `ruff check`.
- **Dependency advisories: 27 → 1.** `pip-audit` (non-blocking in `security.yml`, so this had been
  accumulating quietly) reported 27 known vulnerabilities across 8 packages. Seven were fixable and
  were bumped one package per commit, each with the full gates: **urllib3 2.5.0 → 2.8.0**,
  **requests 2.32.5 → 2.34.2**, **pygments 2.19.2 → 2.21.0**, **cryptography 48.0.0 → 50.0.1**,
  **idna 3.10 → 3.20**, **msgpack 1.2.0 → 1.2.2**, **pip 26.1.2 → 26.2.1**. All are transitive
  dev/extras dependencies; **no `pyproject.toml` floor moved**, so downstream resolution is
  unchanged, and the lock stayed at 184 packages with nothing added or removed. The cryptography
  two-major jump additionally smoke-tested the chain it feeds (`twine check dist/*` PASSED;
  keyring/SecretStorage/id import).
- **The one that remains is `diskcache` and it cannot be bumped**: PYSEC-2026-2447 /
  CVE-2025-69872, unsafe pickle deserialization, **no fixed release** (upstream's last release was
  2023). It is settfex's only flagged **runtime** dependency. Exploitation requires write access to
  the cache directory (`~/.settfex/cache` by default, created with the process umask), so the
  default single-user install is low-risk, while a shared or explicitly-passed `cache_dir` is not.
  Recorded, not silenced — the monthly drift report's standing note now names it so it is not
  re-triaged as "nothing to bump" every month.
- **The monthly drift report now watches the two hand-maintained pins it previously only claimed
  to watch** (`dependency-drift.yml`). uv is not a lock entry, so `uv tree --outdated` is blind to
  the `version:` input on `setup-uv`; the workflow printed that pin as a hardcoded literal and
  compared it to nothing. It now compares the pin against the latest uv release, flags the seven
  `setup-uv` steps disagreeing with each other, and checks that `uv.lock` and the pre-commit rev
  still agree — the half-applied 2-place ruff change that nothing else can fail. The report never
  fails the job; it reports. Found by reading issue #109: the pin had sat at 0.11.33 for the 53
  days since uv 0.12.0.
- **Report bullets are written to a file instead of round-tripping through `${{ }}`.** A status
  string containing backticks, interpolated into a later `echo "..."`, is command substitution —
  the pre-existing STALE-lock branch would have rendered as bash *running* `uv lock` inside the
  report step. It had never fired because the lock had never been stale.
- `CLAUDE.md`: the uv-pin gotcha said "all six `astral-sh/setup-uv` steps"; there are seven
  (`dependency-drift.yml` added the seventh). The ruff gotcha no longer restates the current
  version — it points at `uv.lock` + `.pre-commit-config.yaml`, which cannot go stale.

## [0.20.0] - 2026-09-19

### Added

- **Stock Info service** (`settfex/services/set/stock/info.py`) — `GET /api/set/stock/{symbol}/info`,
  the quote-page header payload, and the **only** source in the library of a symbol's trading
  `sign` (`SP`/`NC`/`NP`/`CB`/`CS`/`CC`/`XD`…). Live-probed 2026-09-19: the stock list carries no
  sign field at all (`remark` is `""` on all 3,954 rows) and index-composition rows cover common
  stocks only, so this endpoint is the only route to a warrant's, DW's or DR's sign.
  - `StockInfo` — 53 fields across price/OHLC, floor/ceiling, best bid/offer, market status,
    reference data (par, tick size, 52-week range, underlying), derivative terms
    (`exercise_price`, `exercise_ratio` verbatim, `ttm`, moneyness), the nested `Inav` block for
    ETFs, and the valuation block. Serves every security type SET lists — stocks, `-F`/`-P`/`-Q`,
    warrants, DWs, DRs, ETFs, unit trusts — with type-specific fields `None` where they do not
    apply.
  - Sign helpers, because SET packs several codes into one comma-separated string
    (`"SP, CB, CS, CC"` is a real value, and only 1 of the 28 suspended stocks on 2026-09-19 had a
    bare `"SP"`): `signs` and `is_suspended` as **computed fields** (so the parsed form survives
    `model_dump()` into Parquet/JSON), plus `has_sign()`, `best_bid`/`best_offer`, `asset_type`,
    and a module-level `parse_signs()` usable on raw composition rows.
  - `StockInfoService.fetch_stock_info()` / `fetch_stock_info_raw()`, convenience
    `get_stock_info(symbol)`, and `Stock.get_info()` / `get_signs()` / `is_suspended()` —
    deliberately **not** cached, unlike the profile-derived accessors: this is live trading state.
  - Deliberately **no `lang` argument**: the endpoint has no language dimension (`?lang=en` and
    `?lang=th` are byte-identical, and both names always come back as `name_en`/`name_th`), the
    same shape as the analyst-consensus table endpoint.
  - Exported from `settfex`, `settfex.services.set` and `settfex.services.set.stock`. Purely
    additive — the public-API surface golden records 0 removals.
  - Docs `docs/settfex/services/set/info.md`, notebook `examples/set/20_stock_info.ipynb`,
    verification script `scripts/settfex/services/set/verify_stock_info.py`, 45 unit tests
    (100% coverage of the new module), a `stock_info` model-contract golden, and a live
    integration probe.

### Dependencies

Five Dependabot bumps merged into this release, one package per PR per the Dependency policy;
every lock diff moved only the named package.

- **curl-cffi 0.16.2 → 0.16.3** (runtime). Gated by the live-probe protocol, because 0.16.3
  carries a TLS-fingerprint change (*"fix tls_signed_cert_timestamps not applied"*, upstream
  PR #833) and the unit suite mocks HTTP. Evidence: before/after `pytest -m integration` with
  `SETTFEX_PROBE_CLEAR_CACHE=1` over all six live probes — **0 structural differences** (no
  added/removed fields, no new nulls); a deliberately cold run with `~/.settfex/cache` deleted
  completed warmup + fetch against the Incapsula-protected origin in 0.16 s, so no cached cookie
  could have masked a rejected fingerprint; `tests/test_impersonate_target.py` green against the
  installed 0.16.3.
- **matplotlib 3.11.1 → 3.11.2** (`examples` extra), **tqdm 4.70.0 → 4.70.1**
  (dev / `examples` / `progress`), **build 1.6.0 → 1.6.1** (dev).
- **`astral-sh/setup-uv` 10.0.1 → 10.1.0** (CI action ref only — the hand-pinned
  `version: "0.11.33"` uv-binary input is untouched, as Dependabot cannot see it).

### Fixed

- `examples/README.md` listed only 18 SET notebooks while claiming 19; notebook 19 (Analyst
  Consensus) was never added to the index. Both it and 20 are now listed.
- `AGENTS.md` stated the top level re-exports "22 callables" and `settfex.services.set` "36";
  the measured values were already 23 and 41 before this change (24 and 43 after it).


## [0.19.2] - 2026-08-31

Dependency refresh with enforced backward-compatibility evidence. No library code changed in this
release — the compatibility gates below were added **first**, and every dependency bump was then
judged by them, one package per commit.

### Added

- **Backward-compat gates** — nothing in the repo previously prevented a dependency bump from
  silently breaking downstream consumers:
  - `tests/test_public_api_surface.py` + `tests/golden/api_surface.json`: a deterministic
    structural snapshot of the entire public surface (function/method signatures, exception MROs,
    Pydantic fields with aliases/required flags/defaults, computed fields vs plain properties,
    enum members, endpoint constants). Any removed or renamed export, changed signature, changed
    default, or required↔optional flip now fails the suite. Also pins the two-site version sync
    (`pyproject.toml` vs `settfex.__version__`). Regenerate only for an intended surface change:
    `uv run python -m tests.test_public_api_surface --regen`.
  - `tests/test_model_contract.py` + 13 goldens under `tests/golden/model_contract/` (one
    representative model per service family): `model_validate(input).model_dump(mode="json")`
    locked byte-for-byte, deliberately covering the repo's known serialization traps — the
    `Holiday` trailing-`" *"` footnote, `YieldCurve` computed fields on a rolled-back date, a
    nanosecond `+07:00` timestamp, a `Z`-suffixed UTC datetime, and long-precision floats.
  - `tests/test_impersonate_target.py`: every impersonate default the package ships (`chrome120`
    in `FetcherConfig`/`SessionManager`, bare `"chrome"` in `HTTPClient`) must be a member of the
    installed curl_cffi's accepted-target enumeration (`BrowserTypeLiteral`).
  - `tests/integration/test_live_endpoints.py`: five opt-in live probes through the public
    `get_*()` entry points (stock list, highlight data, TFEX series, holidays with the patient
    retry config, ThaiBMA curve), excluded from the default run via `-m "not integration"` and
    run with `uv run pytest -m integration --no-cov`. `SETTFEX_PROBE_DIR` dumps structural
    evidence for before/after diffs; `SETTFEX_PROBE_CLEAR_CACHE=1` clears the session cache so a
    TLS-fingerprint regression cannot hide behind cached cookies.
- **Drift detection, so this refresh does not need repeating by hand**: a monthly
  `dependency-drift.yml` workflow maintains a standing outdated-report issue
  (`uv tree --outdated --depth 1 --all-groups` on the pinned uv); CI's lint job now runs
  `uv lock --check` (the existing `--frozen` installs never validated lock-vs-pyproject
  consistency); release.yml now asserts the built wheel ships `settfex/py.typed` and that the
  tag matches `settfex/__init__.py` in addition to `pyproject.toml`.
- **Dependency policy** section in `CLAUDE.md`: constraint style (`>=` floors, no caps without
  evidence), the one-package-per-commit upgrade protocol, the four backward-compat levels with
  their enforcement tests, and the mandatory curl_cffi live-probe rule.

### Changed

- Dependency locks refreshed to latest stable — **pyproject floors untouched**, so downstream
  resolution is unchanged: pydantic 2.11.9 → 2.13.5 (with pydantic-core 2.33.2 → 2.46.5),
  curl-cffi 0.16.1 → 0.16.2, build 1.5.0 → 1.6.0, mypy 2.3.0 → 2.3.1, pytest 8.4.2 → 9.1.1
  (dev-only major; 9.1.1 specifically, because 9.0.x silently ignored `--strict-markers` from
  `addopts` — verified fixed here empirically), pytest-asyncio 1.2.0 → 1.4.0, pytest-cov
  7.0.0 → 7.1.0, ruff 0.13.2 → 0.16.5. loguru (0.7.3) and diskcache (5.6.3) were already at
  latest. The pydantic bump was proven byte-identical on all 13 serialization goldens; the
  curl-cffi bump was live-probed before/after with a cleared session cache (all five response
  shapes identical, impersonate targets and `AsyncSession` signatures unchanged).
- **ruff is unfrozen** (frozen at 0.13.2 since 2026-08-25; Dependabot bumps rejected 3× in
  #61/#78/#88). The freeze's deferred question is settled with `extend-exclude = ["*.md"]` under
  `[tool.ruff]`: ruff 0.16 formats Python code blocks inside Markdown by default, and the
  exclusion preserves pre-0.16 behavior byte-identically, keeping the column-aligned doc code
  samples intact. Three minor versions of new stable rules and the 2026 formatter style produced
  **zero** findings and zero reformats in this codebase. The `.pre-commit-config.yaml` rev moved
  in lockstep; the Dependabot server-side ignore stays (ruff bumps remain manual, watched by the
  monthly drift report).
- Coverage figures in `CLAUDE.md` refreshed 86.65% → 86.87% (the new gates raised measured
  coverage; the enforced floor stays 85%). `asyncio_default_fixture_loop_scope = "function"` is
  now pinned explicitly (the suite has no async fixtures — this freezes current behavior).

### Internal

- `docs/guide/PYTHON_LIBRARY_BEST_PRACTICES.md` still said "Aim for >80% coverage". It reads as
  generic advice but is explicitly a document about *this* library ("best practices followed in the
  `settfex` library"), so it was a repo claim sitting **below the enforced 85% floor** — the last
  one left after the 0.19.1 prompt sweep. It now names `--cov-fail-under=85` and says the floor is
  enforced rather than aspirational. `CLAUDE.md` needed no change at the time this was written:
  both of its figures read 86.65%, accurate until this release's new tests moved measured coverage
  to 86.87% (refreshed above).

**Backward compatibility:** the public API surface, the Python floor (`requires-python >= 3.11`),
and every dependency lower bound are unchanged in this release. Evidence, not assertion: the API
surface was snapshot-diffed before and after the whole refresh and is **byte-identical**; Pydantic
serialization output is **byte-identical** on all 13 model-contract goldens across the
pydantic-core 2.33 → 2.46 jump; live SET/TFEX/ThaiBMA probes pass before and after with identical
response shapes. These guarantees are now permanently enforced by
`tests/test_public_api_surface.py` and `tests/test_model_contract.py` — a future change that
breaks any of them fails the test suite rather than shipping silently. No behavior change of any
kind ships in this release.

## [0.19.1] - 2026-08-26

### Internal

- The AI-agent prompt files under `.github/prompts/` asked for **90% coverage** while the enforced
  gate is **85%** (`--cov-fail-under`), so an agent following them was working to a number the repo
  does not check. All now state 85% and name the setting that enforces it, so the figure points at
  its instrument rather than drifting again — five surfaces across three files:
  `Coding.prompt.md` (the requirement and the completion checklist), `Python-Architect.prompt.md`
  (the strategy guidance and the review checklist), and `Prompt-Engineer.prompt.md`, where the
  number sat inside a worked example of a well-formed prompt — not a requirement, but precisely the
  kind of sample that propagates a stale figure into generated prompts.
- `Coding.prompt.md`'s separate **"100% coverage for public APIs"** requirement was removed rather
  than rescaled. It was the last coverage figure in the repo that nothing measured: coverage is
  enforced repo-wide by `--cov-fail-under`, which has no notion of a public-API subset, so the line
  could never pass or fail anything. The enforced 85% floor is now the single coverage number an
  agent is asked to meet.

## [0.19.0] - 2026-08-25

### Changed

- **pandas 3 support (2.3.3 → 3.0.5), and it changes what `to_dataframe()` gives you.** settfex
  still supports `pandas>=2.0.0`, so **the same call now differs by installed pandas**:
  - A **missing value in a string column is `NaN` on pandas 3** (column typed `str`) where it was
    **`None` on pandas 2** (column typed `object`). `value is None` silently stops matching —
    **`pd.isna(value)` is the portable check.** This is user-visible on every nullable string the
    library exposes, e.g. `research_url` for a broker that published no PDF, or `youtube_url` for
    an upcoming earnings call.
  - Tz-aware datetime columns move `datetime64[ns, +07:00]` → `datetime64[us, +07:00]`. Values are
    unchanged; only the resolution differs. **No test caught this** — it was found by running the
    same fixture through both majors and diffing.
  - `NaN` is **not valid JSON**, so `json.dumps(df.to_dict("records"))` emits a bare `NaN` token.
    Python's own `json.loads` accepts it, but strict parsers (`JSON.parse`, most non-Python
    consumers) reject it. Use `df.to_json()`, which correctly writes `null`.
  - Verified safe: **`df.attrs` survives** copy, column selection and `head()`, so the forecast-year
    metadata on the analyst-consensus frames is intact — and **pyarrow is not required** by
    pandas 3; the `str` dtype falls back to a numpy object store.

  The suite is green on **both** majors (882 passed under 3.0.5 and under 2.3.3). Documented in
  `CLAUDE.md`, as an agent-facing trap in `AGENTS.md`, and in the analyst-consensus service doc.

### Fixed

- `AnalystConsensus.to_dataframe()`'s docstring claimed `last_update_date` is typed `object`
  because it "mixes timezone-aware datetimes with None". It is not, and was not on pandas 2
  either — all SET timestamps share the `+07:00` offset, so pandas coerces the column to a
  tz-aware `datetime64` with `NaT` for the missing entries. The same stale claim was repeated as
  an `# object -> datetime64` comment in `docs/settfex/services/set/analyst_consensus.md`; both
  now describe what actually happens.

### Internal

- **Coverage floor raised 45% → 85%** (`--cov-fail-under` in `pyproject.toml`). The old floor was
  set "just below current coverage (~49%)" with an "80% goal"; actual coverage had since reached
  **86.65%**, so both halves of that comment were wrong and the gate was guarding a level cleared
  long ago — a regression could have halved coverage without turning CI red. Headroom at the new
  floor is ~115 new all-uncovered statements, so landing a large service with no tests is meant to
  trip it. Verified in both directions: the suite passes at 85 and fails at 95.
- **`--cov-branch` added to the pytest defaults so a local run measures what CI measures.** CI
  passes `--cov-branch` explicitly, and branch coverage scores ~1.3 points below statement-only
  (86.65% vs 87.99%) — but `--cov-fail-under` applied to both, so the *same* floor meant two
  different things depending on where it ran, and the local number was the falsely reassuring one:
  a change sitting at 85.5% locally would have failed CI at ~84.2%. Both now report 86.65%.
  Every surface restating the old floor moved with it — the `pyproject.toml` comment,
  `CONTRIBUTING.md` ("target ≥80%" → the enforced 85% floor), the two ">80% coverage" claims in
  `CLAUDE.md`, and the historical `COMPREHENSIVE_AUDIT.md` metric row, which keeps its
  point-in-time "gate = 45%" value but is now labelled as history with a pointer to what
  superseded it.

- Dev/CI dependency bumps (lockfile only — no `pyproject.toml` constraint changes): notebook
  7.6.0 → **7.6.2**, pre-commit 4.6.0 → **4.6.2**, tqdm 4.69.0 → **4.70.0**, twine 6.2.0 → 7.0.0.
  (notebook, pre-commit and tqdm landed in two rounds — the second round was raised by Dependabot
  only after the queue below was unblocked.) `twine` is a break-glass tool
  only — the release path publishes through `pypa/gh-action-pypi-publish` over OIDC and invokes
  no workflow that uses it.
- `astral-sh/setup-uv` bumped v9.0.0 → v10.0.1 across all six workflow steps
  (`ci.yml`, `release.yml`, `security.yml`). The hand-maintained `version: "0.11.33"` **input** is
  unchanged — Dependabot bumps action refs, never action inputs, so that pin still moves only by
  hand.
- **ruff is frozen at 0.13.2 and removed from Dependabot's watch list.** Ruff 0.16+ formats Python
  code blocks inside Markdown, so `ruff format --check` wants to reformat 34 `.md` files and
  collapse the column-aligned inline comments in every doc code sample. The bump was proposed and
  rejected three times (#61 → #78 → #88); #88 was closed with `@dependabot ignore this dependency`,
  which ends the cycle permanently. Re-enabling means re-opening #88, and settling the
  `extend-exclude = ["*.md"]` question first — see the "Ruff is FROZEN at 0.13.2" gotcha in
  `CLAUDE.md`.
- Dependency-queue cleanup: the `uv` ecosystem was sitting at its `open-pull-requests-limit: 5`
  with all five slots consumed by stale PRs, which blocked Dependabot from opening **any** new
  `uv` PR — a security bump included. Clearing the stale backlog took open PRs 6 → 1, and
  Dependabot immediately re-scanned the freed slots and proposed four updates it had been unable
  to raise (notebook 7.6.2, pandas 3.0.5, tqdm 4.70.0, pre-commit 4.6.2) — direct evidence the
  channel had been blocked rather than merely untidy. **No ruff PR was raised in that re-scan**,
  confirming the ignore holds.
- **curl-cffi 0.13.0 → 0.16.1** (#96, superseding #89) — the core HTTP dependency behind browser
  impersonation and the Incapsula bypass. Six `# type: ignore` comments on `impersonate=` were
  removed as part of the bump (`utils/http.py:40`, `utils/session_manager.py:360`/`:423`,
  `utils/data_fetcher.py:240`/`:247`/`:253`): curl-cffi 0.16 widened that parameter to
  `Optional[Union[BrowserTypeLiteral, str, Fingerprint]]`, so passing a plain `str` is legal and
  `mypy --strict` flagged all six as `unused-ignore`. The package still ships `py.typed`, so the
  call sites remain type-checked — this removes redundant suppression, not the check itself.
- **The curl-cffi bump was verified live, because the unit suite cannot verify it.** All 882 tests
  mock the HTTP layer, so every one of them passes whether or not impersonation still defeats bot
  detection. Each distinct network path was therefore exercised for real against 0.16.1: a
  session-warmed SET GET, the large SET stock-list payload (3,954 securities), Settrade on its
  separate Incapsula cookie domain, the stateless TradingView scanner POST, and ThaiBMA — 5/5.
  A control probe confirms the check is not vacuous: the same SET endpoint answers **403** to a
  bare `AsyncSession` request *even with `impersonate="chrome120"` set*, so it is the
  `SessionManager` cookie warmup plus referer that carries the bypass, and that chain is intact.

## [0.18.0] - 2026-08-16

### Added

- **Analyst Consensus (IAA) service** (`settfex/services/set/stock/analyst_consensus.py`) — broker
  target prices, earnings forecasts and research PDF links for a SET stock, from the library's
  first **`www.settrade.com`** host. This is the data behind the `tableAnalystConcensus` table on
  Settrade's quote page; the page is a client-rendered Nuxt app, so the service calls the JSON
  endpoints its bundle calls rather than parsing HTML.
  - `GET /api/set-fund/consensus/stock/{symbol}/consensus` →
    `AnalystConsensusService.fetch_analyst_consensus()` / `get_analyst_consensus()` returning an
    `AnalystConsensus`: four aggregate rows (`average`/`median`/`high`/`low`, typed
    `ConsensusStatistic` and labelled by their payload key) plus one `AnalystConsensusRow` per
    covering broker with analyst name, recommendation, target price and `last_research_url` (the
    research PDF). Helpers: `count`, `brokers`, `statistics`, `broker_names`, `with_research`,
    `research_urls`, `latest_update`, `broker(name)`.
  - `GET /api/set-fund/consensus/stock/overall?lang=&symbol=` →
    `fetch_overall()` / `get_consensus_overall()` returning a `ConsensusOverallResponse` of
    `ConsensusOverall` rows (last price, coverage count, buy/hold/sell, bullish/bearish, median
    and average target price). **Omit the symbol and it returns every covered SET stock in one
    request** — a market-wide consensus screener.
  - **Two DataFrames**, the feature's headline: `stats_to_dataframe()` for the four aggregate rows
    (labelled by a `statistic` column) and `to_dataframe()` for the per-broker rows including the
    PDF link; `get_analyst_consensus_dataframes()` fetches straight into both. Column names are
    year-agnostic and the year labels ride in `df.attrs`. Requires the optional `dataframe` extra.
  - `Stock.get_analyst_consensus()` (cached per instance) and `Stock.get_consensus_overall()`.
  - `has_coverage` is a **computed** field: a listed stock nobody covers returns HTTP 200 with an
    empty broker list and aggregates zero-filled to `0.0` rather than null, so the flag survives
    `model_dump()` into Parquet. A symbol Settrade has no record of returns **HTTP 500, not 404**
    — including valid SET stocks, DRs and warrants — and is raised as a plain `FetchError`, never
    `SymbolNotFoundError`.
  - Every numeric field is `float | None`: real broker rows null `targetPriceChange`,
    `nextYearPe`, `currentYearPbv` and `nextYearDiv`.
- **`SessionManager` gained a third warmup site, `"settrade"`** (`settfex/utils/session_manager.py`),
  auto-detected from the URL host by `get_session_for_url()`. Incapsula cookies are per-domain: a
  session warmed on `www.set.or.th` is rejected with HTTP 403 on `www.settrade.com`, so a settrade
  URL must never fall through to the SET warmup. Warmup URLs now live in a `WARMUP_URLS` map.
- **`AGENTS.md`** at the repo root — the calling contract for AI agents and LLM tool use: the
  service map across all four hosts, the `get_*()` / `fetch_*()` / `fetch_*_raw()` tiers, the
  warning that the top-level `settfex` package re-exports only a subset of
  `settfex.services.set`, and the failure modes that silently produce wrong answers (HTTP 500 as
  "uncovered", zero-filled aggregates, dd/MM/yyyy news dates, ThaiBMA's silent roll-back,
  percent-vs-basis-point units). `CLAUDE.md` remains the guide for *changing* the library.

### Fixed

- **`SessionManager.reset_instance(site)` no longer resets unrelated sites.** Instance keys are
  `f"{warmup_site}_{browser}"` and the filter used a bare `key.startswith(warmup_site)`, so
  `reset_instance("set")` also matched `settrade_chrome120` and would have silently closed the
  Settrade session. It now matches on the `"<site>_"` prefix. Latent before this release (no two
  existing site names were prefixes of one another).

## [0.17.0] - 2026-08-10

### Added

- **ThaiBMA government bond yield curve services** (`settfex/services/thaibma/`) — the library's
  first fixed-income data and its fourth host (`www.thaibma.or.th`, the Thai Bond Market
  Association). Covers the fitted par curve, the bond quotes behind it, and daily history back to
  **1999-09-15**:
  - `GET /yieldcurve/gov[/{date}]` → `YieldCurveService.fetch_curve()` / `get_government_yield_curve()`
    returning a `YieldCurve` of `CurvePoint` (the standard tenor grid, 1M/3M/6M then whole years)
    plus `BondQuote` rows (yield, day-on-day change, maturity, benchmark/synthetic flags).
    Helpers: `yield_at()`, `interpolate()`, `slope_bps()` (the 2s10s in one call), `to_dict()`,
    `benchmarks`/`bills`/`bonds`, `quote()`, `to_dataframe()`.
  - **Bulk-year history at one request per year** — `GET /yieldcurve/getintpttm?year=` (the
    constant-maturity matrix) and `GET /yieldcurve/getbyyear?year=` (the per-bond matrix) via
    `YieldCurveHistoryService.fetch_history()` / `get_yield_curve_history()` /
    `get_bond_yield_history()`. The full 27-year record is **28 requests** rather than the ~6,600
    a per-day loop would cost; these routes are undocumented and appear only in the ThaiBMA
    website's own JavaScript. Returns a `YieldCurveHistory` whose `rows` carry per-year dynamic
    columns and whose `columns` is the ordered union, with `series()`, `slice()`,
    `columns_by_year()`, `coverage()`, `to_long()` and `to_dataframe(layout="wide"|"long")`.
  - `GET /yieldcurve/avail` + `/availyear` → `YieldCurveAvailabilityService` /
    `get_yield_curve_availability()`, which also clamps history spans so a year ThaiBMA does not
    serve is reported in `unavailable_years` instead of silently vanishing.
  - `ThaiBMA` facade (`get_yield_curve()`, `get_history()`, `get_bond_history()`,
    `get_availability()`) with lazily-constructed, cached services.
- **`StaleDataError`** (a `FetchError` subclass, in `settfex/exceptions.py`) — raised when an API
  answers HTTP 200 with data for a **different date** than was requested. ThaiBMA's curve endpoint
  never 404s on a date: a weekend, a Thai public holiday, or **any future date** silently returns
  the most recent earlier curve. Every `YieldCurve` therefore carries `requested_date`, `as_of`
  and the Pydantic **computed fields** `is_rolled_back` / `rollback_days` (so the audit trail
  survives `model_dump()`), and `on_rollback` selects `"warn"` (default), `"raise"` or `"allow"`.
- Docs at `docs/settfex/services/thaibma/yield_curve.md`, a runnable
  `examples/thaibma/01_government_yield_curve.ipynb`, and a live verification script.

### Notes

Five API behaviours are documented in CLAUDE.md's Known Gotchas, all live-verified 2026-08-10:
the silent roll-back; `yield_percent` in **percent** while `change_bps` is in **basis points**
(proved by differencing consecutive business days); a body of literal `null` for pre-1999-09-15
dates; malformed dates failing two different silent ways (`2026-8-10` → HTML 404, `2026-02-30` →
HTTP 200 with the *latest* curve, both neutralized client-side); and `IsBenchmark`/`IsSynthetic`
never being backfilled before 2013/2014.

## [0.16.0] - 2026-08-03

### Added

- **Asset-type classification** — new `AssetType` StrEnum (`stock`, `stock_foreign`,
  `preferred_stock`, `preferred_stock_foreign`, `warrant`, `dw`, `etf`, `unit_trust`, `dr`,
  `unknown`) mapping SET's `securityType` codes (`S/F/P/Q/W/V/L/U/X`, live-probed
  2026-08-03), exposed as `StockProfile.asset_type` and `StockSymbol.asset_type` properties,
  a `StockListResponse.filter_by_asset_type()` helper (accepts the enum, its value, or a raw
  SET code), and a cached `Stock.get_asset_type()` accessor. Unrecognized codes degrade to
  `AssetType.UNKNOWN` (never raises). There is deliberately no `BOND` member — bonds do not
  appear in SET's stock APIs at all.
- **DR profile service** (`stock/profile_dr.py`) — `GET /api/set/dr/{symbol}/profile` for
  Depositary Receipts (GOOG80, MICRON01, …): issuer/underlying details, verbatim conversion
  ratio, DRx `fractionalTrade` flag, and the TradingView **"Indicative Price"** link
  (`indicativePriceSymbol` expression + `indicativePriceUrl`). `DrProfile.indicative_expression`
  parses the expression and recovers it from the URL's `symbol` query param when the symbol
  field is null (observed for HERMES80/BYDCOM80/NDX01). New `Stock.get_dr_profile()` (cached
  per language) and `Stock.get_tradingview_url()` (`None` for non-DRs). Non-DR symbols get
  HTTP 404 `Invalid DR` → `SymbolNotFoundError` without a "did you mean?" suggestion (the
  endpoint 404s for valid non-DR symbols, so a suggestion would echo the symbol back).
- **DR indicative price from TradingView** (`stock/dr_indicative_price.py`) — evaluates the
  DR's fair-value expression (`underlying × FX ÷ ratio`, in THB) with ONE batch
  `POST scanner.tradingview.com/global/scan` for all legs. The `close` column is the last
  price (~15-min delayed for exchange legs, streaming for FX); the host is stateless and is
  never routed through SessionManager. New models `TradingViewQuote`, `DrIndicativePrice`
  (legs, ratio, `is_delayed`, aware-Bangkok `as_of`) and `DrIndicativeQuotation` (a
  `Quotation` subclass carrying `.indicative` provenance); `get_dr_indicative_price()`
  convenience and `Stock.get_indicative_price()`.

### Changed

- **`Stock.get_latest_price()` is now DR-aware** — for DR symbols it returns the TradingView
  indicative price as a `DrIndicativeQuotation` (its `price` is the fair value; `volume`,
  `value`, `change`, `percent_change` are `None` since nothing traded), falling back to SET
  chart data on any TradingView failure. Non-DR symbols are unchanged (first call per `Stock`
  instance adds one cached DR-profile probe). Opt out per call with
  `prefer_dr_indicative=False`; passing an explicit `as_of` always uses the SET chart path
  (TradingView cannot answer historical instants).
- **`DocumentCategory` is now an `enum.StrEnum`** (was `class DocumentCategory(str, Enum)`).
  The observable difference is string coercion: `str(cat)` and `f"{cat}"` now render the bare
  value (`"financial_statement"`) instead of `"DocumentCategory.FINANCIAL_STATEMENT"`, and a
  format spec such as `f"{cat:<25}"` is now honoured rather than silently ignored. **Everything
  else is unchanged** — equality with the plain string, `.value`, `.name`, `repr()`,
  `json.dumps()`, `isinstance(cat, str)`, `SecDocument.model_dump()` /
  `model_dump(mode="json")` / `model_dump_json()`, and every `SecDocumentList` helper
  (`categories()`, `available_years()`, `years_by_category()`, `filter()`, `summary()`) all
  behave exactly as before; `summary()` output is byte-identical because
  `years_by_category()` already keyed on `.value`.

  If you interpolate a category into a string and depended on the old
  `"DocumentCategory.FINANCIAL_STATEMENT"` form, use `repr(cat)` or `cat.name`. New tests in
  `tests/services/sec/test_financial_report.py` pin this contract.

  This unblocks ruff 0.15+, whose `UP042` rule rejects the `(str, Enum)` pattern.

### Fixed

- **A non-DR symbol no longer logs an `ERROR` on its first `get_latest_price()`** — the DR probe
  behind the auto-switch asks `/api/set/dr/{symbol}/profile`, which answers every non-DR symbol
  with HTTP 404. That 404 is routine control flow ("not a DR"), so it is now logged at `debug`;
  other non-2xx statuses still log at `error`. Without this, every ordinary stock cried wolf in
  the logs once per `Stock` instance.
- **SEC downloads now accept a plain `list[SecDocument]`** — `DocumentDownloadService.download_all`,
  `SecCompany.download_all` and `download_sec_documents` typed `targets` as
  `list[SecDocument | str]`, which (because `list` is invariant) rejected the output of
  `list_documents()` under a type checker — i.e. the documented
  `docs = await sec.list_documents(...)` → `sec.download_all(docs)` flow was a type error for
  every typed consumer, despite working fine at runtime. `targets` is now
  `Sequence[SecDocument | str]`; the parameter only widens, so existing callers are unaffected.

### Internal

- The uv version used by CI is now pinned (`version: "0.11.33"` on all six
  `astral-sh/setup-uv` steps) instead of `"latest"`, so a same-day uv release can no longer
  change a build unreviewed — including `release.yml`, which builds the published artifact.
  Dependabot bumps action refs but never action inputs, so this pin is maintained by hand.
- `uv run mypy .` is green again across all 125 files (package, `tests/`, local `scripts/`). It had
  been failing on stale `CompanyMatch(...)` constructions in `tests/services/sec/` that predate the
  model's required `company_name` / `unique_id` fields, plus one `in` test against the optional
  `SecDocument.file_id`. The CI gate is narrower (`mypy settfex/`), so this never showed up there.
- Dev-dependency bumps: mypy 1.18.2 → 2.3.0, matplotlib 3.10.6 → 3.11.1, notebook 7.4.7 → 7.6.0,
  tqdm 4.68.3 → 4.69.0 (lockfile only — no `pyproject.toml` constraint changes).
- GitHub Actions bumped off the deprecated Node 20 runtime, which the runners had been
  force-upgrading to Node 24: `actions/checkout` v4 → v7, `astral-sh/setup-uv` v5 → v9.0.0,
  `codecov/codecov-action` v4 → v7, `actions/upload-artifact` v4 → v7,
  `actions/download-artifact` v4 → v8, `softprops/action-gh-release` v2 → v3.
  `pypa/gh-action-pypi-publish` stays on the rolling `release/v1` branch (upstream's
  recommended pin). `setup-uv` is pinned to an exact version because it stopped publishing
  floating major tags at v8 — `@v9` does not resolve.

### Documentation

- New service docs `docs/settfex/services/set/profile_dr.md` and `dr_indicative_price.md`, plus a
  new executed example notebook `examples/set/18_dr_and_asset_type.ipynb` (asset-type
  classification, DR profiles, the TradingView URL, and the indicative-price arithmetic).
  README, `examples/README.md`, `examples/set/README.md` and `13_chart_quotation.ipynb` now cover
  the new services and the DR behavior of `Stock.get_latest_price()`.
- Corrected two pre-existing doc errors found while auditing: the README chart-quotation snippet
  called `Quotation.close`, which does not exist (the field is `price`), and `CLAUDE.md` advertised
  `stock.get_balance_sheet()`, a method the `Stock` class has never had.

## [0.15.0] - 2026-07-27

### Added

- **SET Market Holiday service** (`settfex.services.set.holiday`) — the official SET market-closure
  calendar for a year, in English or Thai, via `GET /api/cms/v1/holidays/year/{year}`. Follows the
  standard three tiers: `get_holidays()` → `HolidayService.fetch_holidays()` →
  `HolidayService.fetch_holidays_raw()`.
  - **`Holiday`** — `holiday_date` (timezone-aware, always `+07:00`, `00:00:00` time component;
    aliased from the API's `date` key) and `description`. Descriptions are preserved **verbatim**:
    unlike every other SET model, `str_strip_whitespace` is deliberately **off**, because a
    trailing `" *"` is a SET footnote marker for additional special closures.
  - **`HolidayCalendar`** — container exposing `count`, `dates`, `is_holiday()`, `get_holiday()`,
    `filter_by_month()` and `next_holiday()`. Query methods accept `date` or `datetime` (naive
    datetimes are treated as Bangkok-local, aware ones converted) and do not depend on payload
    ordering.
  - `year` defaults to the current year in **Asia/Bangkok**, never system-local time. Client-side
    validation (`MIN_YEAR` 1975 … `MAX_YEAR` 2100) is a typo guard only.
  - New constant `SET_HOLIDAY_ENDPOINT`; `get_holidays` and `HolidayCalendar` are re-exported from
    the top-level `settfex` package.
  - Docs: `docs/settfex/services/set/holiday.md`; example: `examples/set/17_holiday.ipynb`.

### Fixed

- **The holiday service retries transient HTTP 401s** instead of failing the call. This endpoint
  uses a bare `401` with an empty body as its *only* failure code — for an unrecognized `lang`, a
  missing `lang`, an unserved year, **and** transiently on perfectly valid requests — while
  `AsyncDataFetcher.fetch()` retries exceptions only and never a non-2xx status. `HolidayService`
  therefore retries `401`/`403`/`429` with exponential backoff driven by the existing
  `FetcherConfig.max_retries` / `retry_delay` knobs (no new API surface). On exhaustion the
  `FetchError` message names both possible causes, since the API gives no way to tell them apart.

### Documentation

- Recorded three live-probed limits of the holiday endpoint (2026-07-27), in the module docstring,
  the docs page and `CLAUDE.md` Known Gotchas:
  - **Only the current year is served.** With 2026 returning 200 on every interleaved control
    request, 2024, 2025, 2027 and 2028 all returned HTTP 401 — so this endpoint cannot supply
    history for backtests or next year's calendar for year-boundary arithmetic.
  - **Success rate degrades under polling** (~100% cold → ~35% after ~50 requests → ~12% after
    ~150) and recovers on its own when left idle. Cache the result; holiday data is static.
  - **`is_holiday()` answers "published holiday", not "market closed"** — weekends are absent from
    the payload, and only whole-day closures are expressed (no partial sessions or altered hours).

## [0.14.0] - 2026-07-20

### Changed

- **SEC downloads are now robust for large files by default.** Form 56‑1/56‑2 "One Reports" run
  15–25 MB and were timing out under the 30 s default. The download path now:
  - **Defaults to a 180 s per-file timeout** (`DEFAULT_DOWNLOAD_TIMEOUT`) instead of 30 s, with a
    new `timeout=` parameter on `download_sec_document(s)` / `DocumentDownloadService` (an explicit
    `timeout` wins; a caller-supplied `config` is otherwise honored; max 300 s).
  - **Lowers the default `max_concurrency` from 5 → 3** for `download_all` /
    `download_sec_documents` / `SecCompany.download_all` (large files share bandwidth, so fewer at
    once finish more reliably).
  - **Dedupes by URL:** a statement's *Company* and *Consolidated* rows point to the same zip, so
    `download_all` now downloads each unique file once and returns one result per unique URL
    (e.g. an 18‑year all‑category batch drops from 229 fetches to 153).
- **`download_all` no longer holds every file's bytes in memory when saving to disk.** With
  `dest_dir` set, each returned `DownloadedFile` has `content` emptied after the file is written
  (bytes are on disk; `size` and the new `path` field remain), bounding memory on large batches.
  New `keep_bytes` parameter overrides this (`True` = always keep, default keeps bytes only when
  not saving). Single-file `download_sec_document` still returns the bytes.

### Added

- **`DownloadedFile.path`** — the on-disk `Path` a file was saved to (set by `.save()` and by
  `download_all` when `dest_dir` is used).

## [0.13.0] - 2026-07-20

### Added

- **`SecDocumentList`** — the SEC listing calls (`get_sec_documents`,
  `FinancialReportService.fetch_documents`, `SecCompany.list_documents`) now return a
  `SecDocumentList`, a `list[SecDocument]` **subclass** (fully backward compatible — it is a
  list) with convenience helpers so you can see what's available and download in bulk:
  - `years_by_category() -> dict[str, list[int]]` and `available_years(category=None)` — the
    available reporting years (newest first) per category / overall.
  - `filter(category=None, year=None) -> SecDocumentList` — a subset (e.g.
    `docs.filter(category="form_56_1")`), which composes directly with
    `download_sec_documents(subset, dest_dir=…)` to **download all** of a category/year.
  - `categories()` and `summary()` (a ready-to-`print()` block of years per category).
  - Exported from `settfex.services.sec` and the top-level `settfex` namespace.
  - Note: pass a **wide** `from_date`/`to_date` window to enumerate the full year history — the
    default fetch returns only a recent window. MD&A rows carry a date, not a reporting year.

### Documentation

- The SEC service doc and example notebook (`examples/sec/01_financial_report.ipynb`) now show
  listing the available years and downloading them all (or a filtered subset) — the
  download-all path (`download_sec_documents` / `SecCompany.download_all`) is surfaced clearly.

## [0.12.0] - 2026-07-20

### Added

- **SEC IDISC document services** (`settfex.services.sec`) — list and download the **raw
  disclosure documents** companies file with the Thai SEC (`market.sec.or.th`), for any
  SET/mai-listed issuer. Covers **five categories**: financial statements (the original
  `FINANCIAL_STATEMENTS.XLSX` package), Form 56-1, Form 56-2, Key Financial Ratio, and MD&A.
  - Three tiers: `get_sec_documents()` / `download_sec_document(s)()` (flat convenience, LLM
    entry points) → `FinancialReportService.fetch_documents()` / `DocumentDownloadService`
    (typed `SecDocument` / `DownloadedFile` models) → `fetch_documents_raw()` (raw parsed rows).
  - Unified `SecCompany("CPALL")` facade; company resolver `resolve_company()` /
    `search_companies()` (maps a symbol/name → SEC `uniqueIDReference`).
  - Listing replays the ASP.NET WebForms search (GET fresh `__VIEWSTATE` tokens → form POST →
    HTML-table parse via the stdlib `html.parser`, no new dependency) and follows the
    "display all results" ViewMore pages so large sections are returned in full
    (`follow_view_more=True`). Category filtering, `en`/`th`, and dd/mm/yyyy date windows
    (`datetime.date`/`datetime` objects or strings; ISO strings raise `InvalidDateError`).
  - Downloads return the raw bytes as `DownloadedFile` (with `.save(dest)`), with concurrent
    `download_all()` (bounded, tolerant of per-item failures, optional `tqdm` progress).
    Dead links are detected: the SEC host answers a missing file with an HTML "file not found"
    page under HTTP 200, which raises `FetchError` instead of returning a garbage payload.
  - Verified `market.sec.or.th` endpoints: `POST …/api/company/valuebyuniqueId`,
    `GET`/`POST …/{lang}/FinancialReport/{FS|R561|R562|KFR}`, `GET …/{lang}/ViewMore/{slug}`,
    `GET …/Download?FILEID=…`, `GET …/ipos/Common/IPOSGetFile.aspx?id=…`.
- **`AsyncDataFetcher` extensions** (backward-compatible): form-encoded POST via a new `data=`
  argument (alongside `json_body=`), and a `decode_text=False` flag to fetch binary payloads
  (zip/xlsx/pdf) without the wasteful text decode. Both default to current behavior.
- Example notebook `examples/sec/01_financial_report.ipynb` and service doc
  `docs/settfex/services/sec/financial_report.md`.

## [0.11.0] - 2026-07-19

### Added

- **SET News service** (`settfex.services.set.news`) — company news/disclosures for **all
  stocks** in one call, from `GET /api/set/news/search`: `get_news()` /
  `NewsService.fetch_news()` (typed `NewsSearchResponse` with `count`, `filter_by_symbol()`,
  `filter_today()`, `filter_by_tag()`) / `fetch_news_raw()`, plus a `Stock.get_news()` accessor
  with the symbol pre-filled. Filters: `symbol`, `from_date`/`to_date` (accepts
  `datetime.date`/`datetime` objects or dd/MM/yyyy strings — the API rejects ISO dates with an
  opaque HTTP 400, so strings are validated **eagerly** via the new `InvalidDateError`),
  `keyword`, `source_id` (default `"company"`; pass `None` for all sources — the API silently
  ignores unrecognized values, which the service warns about), and `lang` (`en`/`th`).
  Tz-aware timestamps, SessionManager/Incapsula bypass, and permissive typing for the three
  never-observed alert fields (`viewClarification`/`marketAlertTypeId`/`percentPriceChange`)
  so a future non-null value cannot break parsing. Without date filters the API returns the
  latest-trading-day window (~150–200 items); no pagination observed, so keep windows modest.
- **`InvalidDateError`** in `settfex.exceptions` (subclasses `ValueError`), re-exported from
  the top-level `settfex` namespace, and the `SET_NEWS_SEARCH_ENDPOINT` constant.
- Example notebook `examples/set/16_news.ipynb` and service doc
  `docs/settfex/services/set/news.md`.

### Fixed

- **Docs: corrected the stale services inventory** in `CLAUDE.md`/`README.md` — the TFEX
  underlying-price service (shipped in 0.3.0) was missing from the inventory, the TFEX
  notebook list, and the notebook counts. Totals are now 19 services (16 SET + 3 TFEX) and
  19 notebooks.

## [0.10.1] - 2026-07-18

### Fixed

- **Company Profile: tolerate `startDate: null` on management entries.** SET reports a vacant or
  undisclosed executive seat with `"startDate": null` (and an empty `name`) — e.g. `VIBE` lists
  its top finance-responsibility position that way — so `fetch_company_profile()` raised a
  `ValidationError` (`Management.start_date` was a required `datetime`). It is now
  `datetime | None`. Every prior release (0.1.0–0.10.0) is affected; upgrading is the fix.

## [0.10.0] - 2026-07-17

### Added

- **"Did you mean?" suggestions on `SymbolNotFoundError`**: a mistyped SET stock symbol now carries
  a `.suggestion` attribute (the closest known symbol, via stdlib `difflib`) that agents can read
  programmatically, and the hint is appended to the error message (e.g. `… HTTP 404 — did you mean
  'CPALL'?`). Also exposes a `suggest_symbol()` helper. The suggestion is computed **network-free**:
  it only consults the stock list already fetched earlier in the session (`get_stock_list()`), so a
  404 never triggers an extra fetch, and `.suggestion` is `None` when no list has been fetched yet.
  Index lookups are excluded from stock-symbol matching (`raise_for_status(..., suggest=False)`).

## [0.9.0] - 2026-07-17

### Added

- **Typed exception hierarchy** (`settfex.exceptions`, re-exported from the top-level `settfex`
  namespace): `FetchError` (carrying `status_code`/`symbol`), `SymbolNotFoundError` (HTTP 404),
  `InvalidSymbolError` and `InvalidLanguageError`. The validation errors subclass `ValueError` and
  the fetch errors subclass `Exception`, so existing `except ValueError`/`except Exception`
  handlers keep working. Adds a `Language` (`Literal["en", "th"]`) type alias.

### Changed

- Service calls now raise the typed exceptions above instead of bare `Exception`/`ValueError`
  (e.g. `except SymbolNotFoundError`); `board_of_director` list-shape errors now raise
  `ResponseParseError`, consistent with sibling services. **Backward-compatible at runtime.**
- **`lang`/`language` parameters are now typed `Literal["en", "th"]`** on all public entry points
  (`get_*`, `fetch_*`, `Stock.*`, `SetIndex.*`); `type_id` on the earnings-call APIs is now
  `Literal[1, 2, 3]`. This is a static-typing tightening only — `normalize_language()` stays
  internal and still accepts `eng`/`english`/`tha`/`thai` at runtime.
- Excluded `tests/` and `scripts/` (untyped helper code) from the strict `mypy` gate so
  `uv run mypy .` type-checks the shipped package.

## [0.8.0] - 2026-07-16

### Added

- **Market Index services** — a new `settfex.services.set.index` sub-package covering the
  SET index API (`/api/set/index/...`):
  - **Index directory** — `get_index_list()` / `IndexListService`: all 55 indices across three
    levels (headline `INDEX`: SET, SET50, SET50FF, SET100, SET100FF, sSET, SETCLMV, SETHD,
    SETESG, SETWB, mai; `INDUSTRY`; `SECTOR`), with `filter_by_market()`/`filter_by_level()`
    helpers and `get_index()` lookup that disambiguates the SET-vs-mai industry pairs
    (e.g. `AGRO` vs `AGRO-m`).
  - **Index quotation** — `get_index_info()` / `IndexInfoService`: the index page header data
    (last, change, %change, open/high/low, volume, value, market status, tz-aware timestamp);
    `get_index_info_list()` fetches all headline (or all industry/sector) quotes in one call.
  - **Index composition** — `get_index_composition()` / `IndexCompositionService`: the
    securities used to calculate an index, each with a full quote row (OHLC, change, best
    bid/offer — string prices coerced to float —, volume, value, market cap, P/E, P/B,
    dividend yield, 52-week range, NVDR net volume). SET industries return their sector
    drilldown in `sub_indices`; `SET`/`mai` raise a helpful error (no composition endpoint).
  - **Index chart quotation / latest value** — `get_index_chart_quotation()` and
    `get_index_latest_price()` reuse the stock chart-quotation models and latest-traded scan.
  - **`SetIndex` facade** — `SetIndex("SET50")` with `get_info()`, `get_composition()`,
    `get_constituents()`, `get_chart_quotation()`, `get_latest_price()`, mirroring `Stock`.
  - Index symbols preserve casing (`sSET`, `AGRO-m`); the API resolves paths case-insensitively.
- **Stock list index membership** — `StockSymbol.indices` lists each stock's headline
  sub-index memberships (e.g. CPALL → `['SET50', 'SET50FF', 'SET100', 'SET100FF', 'SETESG',
  'SETWB']`), plus a case-insensitive `StockListResponse.filter_by_index()`.
- Example notebook `examples/set/15_market_index.ipynb` and service documentation
  `docs/settfex/services/set/index.md`.

### Changed

- `get_stock_list()` / `StockListService.fetch_stock_list()` now enrich each stock with its
  index memberships **by default** (one index-directory request plus nine concurrent
  composition requests, ~10 extra requests total). Pass `include_indices=False` for the
  previous single-request behavior. Enrichment failures are logged and degrade to empty
  `indices` lists — they never fail the stock list call. `fetch_stock_list_raw()` is unchanged.

## [0.7.1] - 2026-06-21

### Fixed

- `get_latest_historical_trading`, `LatestHistoricalTrading`, and `LatestHistoricalTradingService`
  are now importable from the top-level `settfex.services.set` (previously only from
  `settfex.services.set.stock`) — the documented top-level import raised `ImportError` on 0.7.0.
- The README "Latest Historical Trading" example used the non-existent fields `pe_ratio` / `pb_ratio`;
  the model fields are `pe` / `pbv`.

### Added

- Documentation page and example notebook for the Latest Historical Trading service.

## [0.7.0] - 2026-06-21

### Added

- **Latest traded price for SET stocks** — on top of the existing chart-quotation service, a
  first-class way to get the most recent *traded* price relative to now. The SET intraday feed
  pre-populates the rest of the session with null/no-trade buckets; these are excluded
  automatically.
  - `get_latest_price(symbol, period="1D", accumulated=False, as_of=None) -> Quotation | None` —
    top-level convenience returning the latest traded quotation (time, price, volume, change), or
    `None` if nothing has traded yet.
  - `ChartQuotation.get_latest_quotation(as_of=None) -> Quotation | None` and
    `ChartQuotation.get_latest_price(as_of=None) -> float | None` (scalar, falls back to `prior`) —
    pure, timezone-safe selection in Asia/Bangkok; `as_of` defaults to now (naive values are
    treated as Bangkok local time).
  - `Stock.get_latest_price(period="1D", accumulated=False, as_of=None)` on the unified Stock class.
  - Hyphenated warrant symbols (e.g. `JAS-W4`) are preserved.
  - The chart-quotation models, service, and `get_chart_quotation` are now also exported from
    `settfex.services.set` (previously only from `settfex.services.set.stock`).

## [0.6.0] - 2026-06-19

### Added

- **Thai YouTube transcripts for earnings calls** (raw text for AI/LLM use), behind a new optional
  `transcript` extra (`pip install "settfex[transcript]"`, backed by `youtube-transcript-api`):
  - `fetch_youtube_transcript(video_id, *, languages=("th",), proxies=None) -> str | None` — a
    generic async wrapper that returns the caption text as one string, or `None` when the video has
    no matching captions / they're disabled / the request is blocked (never raises for those).
  - `fetch_transcripts(items, ...) -> list[EarningsCallItem]` — fills `EarningsCallItem.transcript`
    for every item that has a YouTube video (bounded concurrency, default 3; optional progress bar;
    per-item tolerant; items without a video are skipped).
  - `get_earnings_call_transcript(id, ...) -> str | None` — one presentation's transcript by id.
  - New `EarningsCallItem.transcript: str | None` field (populated only by the above).

## [0.5.0] - 2026-06-19

### Added

- **Concurrent `fetch_all_earnings_calls` + an optional progress bar.** Fetching the whole OPPDAY
  archive now fetches pages **concurrently** (bounded by `max_concurrency`, default 5) after
  learning the total from page 1, so the full ~9520-record crawl drops from **~150 s to ~15 s
  (~10× faster)** at the default concurrency. Opt into a `tqdm` progress bar with `progress=True`
  (new optional `progress` extra:
  `pip install "settfex[progress]"`), or pass a dependency-free `progress_callback(done, total)`;
  both also cover the `enrich=True` phase.
- **`get_all_earnings_calls(...)`** convenience — fetch the entire calendar in one concurrent call.

### Changed

- `fetch_all_earnings_calls` defaults: `page_size` 50 → 200 (fewer requests; the API does not cap
  `page_size`) and `throttle` 0.3 → 0.0 (the concurrency bound now governs load). Results and item
  ordering are unchanged.

## [0.4.1] - 2026-06-19

### Added

- **`get_earnings_call_detail(id)`** / `EarningsCallService.fetch_earnings_call_detail(id)` —
  fetch a single OPPDAY presentation directly by its id (the number in an opportunity-day
  `/vdo/{id}` URL), without going through a list + `enrich`.
- `EarningsCallDetail` now exposes derived **`youtube_video_id` / `youtube_url`** (built from the
  clean `image_path`) and strips stray whitespace from `video_link` — a few legacy records embed
  a newline mid-URL (e.g. `vdo/6319`); `image_path` was added to the model.

### Fixed

- **Earnings Call: tolerate `industry: null`.** The OPPDAY list returns `industry: null` for a
  handful of newly-listed companies (e.g. `ISTORE22`), so fetching deeper pages or a large
  `page_size` raised a `ValidationError` (`EarningsCallItem.industry` was a required string). It
  is now `str | None`. Note: `page_size` is **not** capped by the API — a single request can
  return the entire archive; an earlier doc note claiming a ~100 cap was incorrect and has been
  removed.

## [0.4.0] - 2026-06-19

### Added

- **SET Earnings Call (Opportunity Day) service** (`get_earnings_calls`,
  `get_earnings_calls_dataframe`, `EarningsCallService`, `EarningsCallItem`,
  `EarningsCallResponse`, `EarningsCallDetail`, `FilterOption`): fetches the SET
  "Earnings Call (OPPDAY)" calendar from the stateless opportunity-day backend
  (`POST https://api.lcp.setgroup.or.th/api/v1/investor/search/archive`). Returns typed
  Pydantic models with derived `company_name_clean` / `youtube_video_id` / `youtube_url`
  fields, plus an optional pandas DataFrame (`to_dataframe()`) whose default columns are
  `stock_name, company_name, earnings_call_date, video_clip_time, youtube_url`. Includes
  bounded auto-pagination (`fetch_all_earnings_calls`), opt-in concurrent detail enrichment
  (`enrich=True`), seven filter helpers, and a `*_raw` variant. This host needs no
  cookies/Incapsula bypass, so it uses a plain sessionless fetcher. Not stock-scoped (not on
  the `Stock` class). Adds the `docs/settfex/services/set/earnings_call.md` doc and the
  `examples/set/12_earnings_call.ipynb` notebook.
- **`AsyncDataFetcher` POST support**: `fetch()` / `fetch_json()` now accept keyword-only
  `method="GET"` (default — fully backward compatible) and `json_body`. POST runs through the
  standalone (sessionless) path and the same NaN-rejecting JSON decoder; POST via a persistent
  session is intentionally unsupported (raises `NotImplementedError`).

### Changed

- pandas is now available as an optional `dataframe` extra
  (`pip install "settfex[dataframe]"`); it is required only for the DataFrame convenience and
  is imported lazily, so importing the library never requires pandas.

## [0.3.0] - 2026-06-17

### Added

- **TFEX underlying-price service** (`get_underlying_price`, `TFEXUnderlyingPriceService`,
  `UnderlyingPrice`): fetches the underlying instrument price for a TFEX series via
  `GET /api/set/tfex/series/{symbol}/underlying-price`. For SET50 index options/futures the underlying
  is the **SET50 index spot** — exposes last/prior/high/low, change, total volume/value, and P/E + P/BV.
  Mirrors the existing TFEX service pattern (SessionManager/Incapsula bypass, NaN-rejecting hardened
  parsing, `get_*` convenience function + `*_raw` variant); 100% module test coverage. Adds the
  `verify_underlying_price.py` script and the `examples/tfex/03_underlying_price.ipynb` notebook.

## [0.2.1] - 2026-06-17

Robustness and concurrency hardening release. No public API changes — function
signatures, return types, Pydantic model fields, and `en`/`th` + symbol normalization
are all preserved. See `COMPREHENSIVE_AUDIT.md` for full details and benchmarks.

### Fixed

- **Silent financial-data corruption:** `NaN`/`Infinity` values from the SET/TFEX APIs were
  silently accepted into numeric model fields (prices, P/E, margins). They are now rejected at
  decode time with a clear error that includes the originating symbol and endpoint.
- Parse and validation failures now raise with **symbol + endpoint context** (and per-item
  index for lists) instead of a bare, context-free `ValidationError`/`JSONDecodeError`.
- Replaced unsafe `assert isinstance(data, dict)` in the TFEX trading-statistics and
  series-list raw paths — `assert` is stripped under `python -O` — with explicit, contextful
  errors.
- **Session warm-up stampede:** concurrent cold-start callers each fired their own warm-up
  round-trip (which can trip bot detection); warm-up is now serialized to run at most once.
- Offloaded blocking cache initialization (directory creation + opening the on-disk cache) off
  the asyncio event loop.

### Changed

- Centralized JSON decode + Pydantic validation across all SET/TFEX services into a shared
  internal helper (`settfex/utils/parsing.py`), removing ~111 lines of duplicated boilerplate.
- Hoisted static request headers in `AsyncDataFetcher.fetch()` to a module-level constant.
- Added regression tests for malformed/NaN/partial responses and TFEX coverage
  (test suite 116 → 149; coverage 49% → 61%).

## [0.2.0] - 2026-06-09

### Added

#### New SET Services

- **Chart Quotation Service** — Fetch intraday and historical price chart data with 9 period options (1D, 5D, 1M, 3M, 6M, 1Y, 3Y, 5Y, MAX). Returns OHLCV data points with timestamps, accumulated volume support, and trading intermission handling.
  - `get_chart_quotation(symbol, period="1D", accumulated=False)` convenience function
  - `ChartQuotationService` class for advanced usage
  - Endpoint: `/api/set/stock/{symbol}/chart-quotation`

- **Latest Historical Trading Service** — Fetch latest trading day summary with OHLCV, P/E ratio, P/BV ratio, dividend yield, market cap, and par value.
  - `get_latest_historical_trading(symbol)` convenience function
  - `LatestHistoricalTradingService` class for advanced usage
  - Endpoint: `/api/set/stock/{symbol}/latest-historical-trading`

#### Stock Class Integration
- Added `get_chart_quotation()` method to `Stock` class
- Added `get_latest_historical_trading()` method to `Stock` class

### Changed

#### CI/CD Infrastructure
- Added GitHub Actions CI workflow (`ci.yml`) — Ruff lint, format check, mypy, pytest with coverage
- Added GitHub Actions Release workflow (`release.yml`) — automated PyPI publishing via Trusted Publisher + GitHub Release creation with changelog extraction

## [0.1.0] - 2025-10-06

### 🎉 First Public Release

This is the initial public release of **settfex**, a Python library for fetching real-time and historical data from the Stock Exchange of Thailand (SET) and Thailand Futures Exchange (TFEX).

#### ✨ Features

##### SET (Stock Exchange of Thailand) Services

- **Stock List Service** - Fetch complete list of all stocks on SET/mai with filtering capabilities
- **Stock Highlight Data Service** - Get key metrics including market cap, P/E, P/B, dividend yield
- **Stock Profile Service** - Access listing details, IPO data, foreign ownership limits
- **Company Profile Service** - Comprehensive company info with ESG ratings, governance scores
- **Corporate Action Service** - Track dividends, shareholder meetings, and corporate events
- **Shareholder Service** - Monitor major shareholders and ownership distribution
- **NVDR Holder Service** - Track Non-Voting Depository Receipt holders
- **Board of Directors Service** - Access board composition and management structure
- **Trading Statistics Service** - Historical trading performance across multiple periods
- **Price Performance Service** - Compare stock performance vs sector and market
- **Financial Service** - Balance sheet, income statement, and cash flow data

##### TFEX (Thailand Futures Exchange) Services

- **TFEX Series List Service** - Complete list of futures and options series with filtering
- **TFEX Trading Statistics Service** - Settlement prices, margin requirements, days to maturity

##### Core Infrastructure

- **AsyncDataFetcher** - High-performance async HTTP client with browser impersonation
- **Session Caching** - Intelligent session management for 25x performance boost
- **Thai/Unicode Support** - Full UTF-8 support for Thai characters
- **Type Safety** - Complete type hints and Pydantic validation throughout
- **Smart Logging** - Beautiful logs with loguru, configurable levels

#### 📚 Documentation

- Comprehensive service documentation for all 13 services
- 13 interactive Jupyter notebook examples (11 SET + 2 TFEX)
- Complete API reference with usage examples
- Session caching and performance optimization guides

#### 🚀 Performance

- First request: ~2 seconds (session warmup)
- Subsequent requests: ~100ms (25x faster with session caching)
- Dual-site support: Separate optimized sessions for SET and TFEX APIs

#### 🔧 Technical Highlights

- **Python 3.11+** - Modern async/await patterns
- **curl_cffi** - Browser impersonation for reliable API access
- **Pydantic v2** - Runtime validation and settings management
- **loguru** - Beautiful, powerful logging with rotation and compression
- **diskcache** - Fast, persistent session caching

#### 📦 Package Information

- **License**: MIT
- **Python Support**: 3.11, 3.12, 3.13
- **Async-First**: Full async/await support throughout
- **Type Hints**: 100% type coverage for IDE support

---

For upgrade instructions and migration guides for future releases, see the documentation.

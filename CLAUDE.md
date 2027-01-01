# CLAUDE.md - AI Assistant Context

Essential context and guidelines for AI assistants working on the settfex project.

## Project Overview

**settfex** is a Python library that fetches real-time and historical data from:
- **SET** (Stock Exchange of Thailand)
- **TFEX** (Thailand Futures Exchange)

Released from its GitHub repository by git tag (**no longer published to PyPI since 2026-12-04**;
see `RELEASING.md`), targeting Python 3.11+ with modern async patterns.

## Project Structure

```
settfex/
├── settfex/                    # Main package
│   ├── services/              # Business logic and API integrations
│   │   ├── set/              # SET-specific services
│   │   │   ├── constants.py, list.py, earnings_call.py, news.py, holiday.py,
│   │   │   │   asset_type.py (AssetType StrEnum ← securityType codes)
│   │   │   ├── index/        # Market index services: list, info (quotation),
│   │   │   │                 #   composition (constituents), chart_quotation,
│   │   │   │                 #   index.py (SetIndex facade), utils.py
│   │   │   └── stock/        # Stock services: info (quote block + signs),
│   │   │                     #   highlight_data, profile_stock,
│   │   │                     #   profile_company, corporate_action, shareholder,
│   │   │                     #   nvdr_holder, board_of_director, trading_stat,
│   │   │                     #   price_performance, chart_quotation,
│   │   │                     #   latest_historical_trading, profile_dr,
│   │   │                     #   analyst_consensus (IAA, settrade.com),
│   │   │                     #   financial/, stock.py, utils.py
│   │   ├── tfex/             # TFEX services: list.py, trading_statistics.py, underlying_price.py
│   │   ├── sec/              # SEC IDISC (market.sec.or.th) document services: constants.py,
│   │   │                     #   company.py, financial_report.py, download.py, sec.py, utils.py,
│   │   │                     #   executive_trades.py (Form 59: executives' trades + reports)
│   │   └── bot/              # Bank of Thailand API (gateway.api.bot.or.th, 1.0.0): constants.py,
│   │                         #   auth.py (per-product tokens: arg/env/.env), client.py, models.py,
│   │                         #   interest_rates.py, statistics.py, exchange_rates.py,
│   │                         #   debt_securities.py, holidays.py, license_check.py,
│   │                         #   bank_of_thailand.py (BankOfThailand facade)
│   └── utils/                # http.py, data_fetcher.py, session_manager.py,
│                             #   session_cache.py, _pacing.py, logging.py
├── tests/                     # Mirror of settfex/ with test_ prefix
├── docs/                      # Service docs, guides, solutions
├── examples/                  # 26 Jupyter notebooks (20 SET + 3 TFEX + 2 SEC + 1 BOT)
├── scripts/                   # Verification scripts per service
├── .github/                   # CI and agent instructions
├── pyproject.toml             # uv-based config
└── README.md
```

## Commands

```bash
uv sync              # install dependencies (includes the dev group)
uv run pytest        # run the test suite
uv run ruff check .  # lint
uv run mypy .        # type-check (strict mode)
uv run pre-commit install                                # commit hooks + the pre-push CI gate
uv run pre-commit run ci-local --hook-stage pre-push     # the CI gate by hand (~1 min)
```

**CI must pass before merge, and runs locally first (since 2026-12-01).**
- **Required on `main`:** the ruleset "Protect Main Branch" requires `Lint & Type`,
  `Test (py3.11)` through `Test (py3.15)` and `pre-commit (all files)`.
- **The names are the contract.** Rename a job or change the Python matrix, and the ruleset must
  change in the same PR. Otherwise every PR waits for a check that no longer exists.
- **That is why `ci.yml` has no path filter:** a filtered workflow that never starts leaves its
  required checks pending forever.
- **The pre-push hook (`ci-local`)** runs CI's command list on the development interpreter
  before every push, so a red run is caught locally.

## Architecture Principles

1. **Modular Design**: Clear separation between SET and TFEX services
2. **Service Layer**: All external API interactions encapsulated in `services/`
3. **Utilities**: Reusable helpers in `utils/` for cross-cutting concerns
4. **Type Safety**: Full type hints and Pydantic validation throughout
5. **Modern Python**: Python 3.11+ with async/await patterns
6. **Testing**: Comprehensive pytest coverage (**90% CI floor**; the live number is the `Total coverage` line of any CI test job)
7. **Documentation**: Maintained docs for all public APIs

## Development Guidelines

### Code Style
- PEP 8 with 100-char line length; Ruff linting; mypy strict mode
- All functions must have type hints

### Dependencies
- **curl_cffi**: Async HTTP with browser impersonation (replaced httpx 2025-10-01)
- **loguru**: Structured logging with colored output, rotation, compression (replaced stdlib logging 2025-10-01)
- **pydantic**: Runtime validation and settings management
- Minimize external dependencies

### Testing
- Write tests for all new features; mock external API calls
- Use pytest fixtures in `conftest.py` for shared setup
- Maintain coverage at or above the **90%** CI floor (`--cov-fail-under=90` in `pyproject.toml`; raised from 85 on 2026-12-01). The live number is in CI's coverage report, not here: this sentence said 86.87% while the suite measured 92.71% (2026-11-30). `--cov-branch` is in the pytest defaults so a local `uv run pytest` reports the same number CI does

### Live probes — politeness budget (these are other people's servers)

Live probing is how almost every real bug in this repo was found, and it is also how you get the
whole project blocked. **Earned 2026-09-20:** a sweep of 929 symbols against `market.sec.or.th` at
concurrency 8 drew `curl: (56) Connection reset by peer`, then a WAF block page — **HTTP 200 with
an HTML body reading `Request Rejected`** — for every subsequent request, for roughly an hour. The
evidence from that sweep was unusable, and the host stayed hostile long after the script stopped.

- **Concurrency 1** for any sweep over more than a handful of symbols, with **jittered** sleeps
  (~1-2 s) between requests. The concurrency limits in the services are for a *user's* workload,
  not for a research sweep.
- **Set an explicit request budget before starting** — "≤ 60 requests" — and make the script stop
  at it. A probe with no budget becomes a load test by accident.
- **Stop at the first WAF signal** and do not retry: a connection reset, an HTTP 200 whose body is
  a block page, or a 429. Retrying deepens the block, and fast retries deepen it fastest.
- **A sample beats a census.** 156 symbols across all nine `securityType` codes answered the
  `resolve_company` question as well as 929 would have, at a sixth of the cost.
- **A block page is not a parse failure — since 0.25.0 it raises `BlockedError`.** The fetcher
  recognises SEC's BIG-IP page (`<title>Request Rejected</title>` + `Your support ID is:`) on the
  first 2xx that carries it, raises without retrying, and batches (`download_all`) stop sending. The SEC download path also recognises it under a
  **non-2xx** status (0.26.0), and it is an `UnexpectedPageError` carrying the answer. It subclasses `ResponseParseError`, so every older
  handler still catches it — which also makes it a `ValueError`: catch `BlockedError` first.
  SET's Incapsula page is recognised since 2.1.0 (`BlockedStatusError`; see the Incapsula gotcha
  below) (0.30.1 also
  recognised ThaiBMA's "automated access is not permitted" page; that service was removed in 1.0.0). **Since 0.28.0
  Akamai Bot Manager's interstitial challenge is recognised too** (`BotChallengeError`, a
  `BlockedError`: needs both `bm-verify` and `/_sec/verify` in a small body). Since 2026-11-11 it
  has answered SEC's iDisc listing GET intermittently (HTTP 200, `text/html`): every night in a
  downstream archive's 20:00 probe, but not on every request by day (see the Akamai gotcha below).
  settfex never solves it. Before 0.25.0 a
  download **saved the block page as the filing** (it has no Content-Type). When one fires in the
  wild, `exc.body` (support ID screened) is the byte-exact fixture the synthetic test page is
  waiting to be replaced by.

### Scheduled actions need an absolute time — relative words are ambiguous

A time-bound instruction must carry **a date, a clock time and a timezone**: *"at or after
2026-09-21 17:00 ICT"*. If one is missing, **ask** — do not infer it from when the message appears
to have been written.

**Earned 2026-09-20/21.** A GO reading *"after 17:00 ICT today"* was written on a Sunday and acted
on the following Monday morning. By then "today" had silently re-pointed at a new date, and the
window it named had not only passed — the replacement window landed in the middle of SET's live
trading session, on the machine that carries non-backfillable market capture. The instruction was
perfectly clear when written and wrong when read, and nothing in it could show that.

- **Relative words are the hazard**: *today, tonight, tomorrow, this evening, in an hour, later,
  after close*. A conversation can be paused, compacted, resumed the next day, or forwarded — the
  word survives the day it was written in.
- **Anchor to the event, not the hour, when the event is what matters**: "after the SET close"
  means 16:30 ICT on a *trading day*, which is not the same instruction on a Sunday.
- **Check the clock before acting on any timed instruction**, and if the named window has passed,
  say so and re-ask rather than substituting the nearest equivalent. A window chosen to avoid
  market hours does not survive being shifted by a day.
- Write times back the same way. A report saying *"probe at 17:00"* inherits the same defect.

### Run the command yourself — never hand one back

**Any non-privileged command is yours to run: `git`, `gh`, `uv`, the test suite, read-only
inspection.** Run it and put its output in the report. Only **sudo** and **infrastructure
decisions** go to the operator.

"Here's the command to check it" is not a report — it is the work, handed back. The operator is
frequently on a phone, remote, and unable to run anything; a command he cannot execute is a dead
end, and a claim backed by a command nobody ran is unverified.

- Verify by running, then quote the actual output. Do not describe what the output would be.
- This includes the boring ones: `git log`, `git diff --stat`, `gh issue view`, `ls`. If it
  supports the claim, run it.
- Exceptions are narrow: anything needing `sudo`, anything that changes infrastructure the
  operator owns, and anything on another owner's workload (see the shared-host rule).

### Documentation
- Update docs when adding features; include docstrings for all public APIs
- Keep Jupyter notebook examples up-to-date

## Communication language

- All prose you write is in English: reports and chat replies to the operator, commit messages,
  PR descriptions, GitHub issues and comments, docs, ADRs, and code comments.
- Thai appears only as verbatim source data: document titles, labels (e.g. `สอบทาน`), company
  names, URLs, quoted page text, and fixture contents. Keep it exactly as the source has it —
  never translate or transliterate the data itself.
- When a Thai value's meaning matters to the reader, add an English gloss next to it:
  `สอบทาน` (reviewed).

## Common Tasks

### Adding a New Service
1. Create the module in `settfex/services/{set,tfex,sec,bot}/` — four packages, one per host
   family (SET/TFEX share `www.set.or.th`; `sec` is `market.sec.or.th`; `bot` is
   `gateway.api.bot.or.th`). A new host gets its own package, never a module inside another's.
2. Add tests in the mirrored `tests/services/{set,tfex,sec,bot}/`. Fixtures captured live go
   in with their provenance (see `tests/services/sec/fixtures_sec/README.md` for the convention:
   raw bundles stay gitignored under `tmp/`, committed fixtures are derived verbatim and hashed).
3. Update the package's `__init__.py` (and `settfex/__init__.py` for the `get_*()` entry point) to
   export the service; regenerate and review the L1 golden (`tests.test_public_api_surface`).
4. Join the hand-maintained lists: a model in `tests/test_model_contract.py` `REGISTRY` (plus its
   input JSON), the `get_*()` in `tests/services/test_fault_matrix.py` `ENTRY_POINTS`, any new
   exception in AGENTS.md, and a list-like container in `tests/test_typing_surface.py`.
5. Document with docstrings + a page under `docs/settfex/services/<package>/` + an absolute-URL
   link in README. A verification script in `scripts/settfex/services/<package>/` is fine but
   **local only**: `scripts/` is gitignored, so it never reaches a PR.
6. Add a Jupyter notebook example in `examples/<package>/`
7. Update `CLAUDE.md` (Services Inventory count + table row, Project Structure tree, notebook
   count, and Known Gotchas if any) and AGENTS.md, and add the entry to `CHANGELOG.md` — the
   canonical release history

### Adding Utility Functions
1. Add to appropriate module in `settfex/utils/` or create new one
2. Add tests in `tests/utils/`; ensure utilities are generic and reusable

## Service Design Patterns (Must Follow)

Every service follows this consistent pattern:
- **Pydantic models** for all data with full type annotations
- **Two fetch methods**: `fetch_*()` returns Pydantic models; `fetch_*_raw()` returns raw dicts
- **Convenience function**: `get_*()` top-level function for one-line access
- **Dual language**: `en`/`th` support via `normalize_language()` (accepts: en/eng/english, th/tha/thai)
- **Symbol normalization**: Auto-uppercase via `normalize_symbol()`
- **SessionManager**: All cookie/bot-detection handled automatically (no manual cookie params).
  **Exception — the SEC IDISC host (`market.sec.or.th`): every SEC service runs
  `use_session=False`** (copy the caller's config with `model_copy(update={"use_session": False})`).
  The host is stateless, `get_session_for_url()` would warm it as SET, and a POST through a
  persistent session is refused outright (`AsyncDataFetcher._make_request` supports GET only) — and
  the SEC document listing and the company search are POSTs. The Bank of Thailand gateway and the
  earnings-call API are stateless the same way (see their gotchas).
- **Async-first**: All I/O uses async/await via `AsyncDataFetcher`
- **Bot bypass**: Symbol-specific referer header + SessionManager cookies (Incapsula bypass)

**Why the three tiers (for humans *and* AI agents):** `get_*()` is a flat, one-call convenience function — the intended **LLM tool-calling entry point** (do not remove this layer when "simplifying"); `fetch_*()` returns validated Pydantic models, giving structured, schema-checked output that lowers hallucination risk for agents; `fetch_*_raw()` returns the raw API dict as an escape hatch for debugging or fields not yet modeled.

Typical usage:
```python
from settfex.services.set import Stock, get_highlight_data, get_stock_list

stock = Stock("CPALL")
data = await stock.get_highlight_data()    # via unified Stock class
data = await get_highlight_data("CPALL")   # or convenience function
all_stocks = await get_stock_list()        # no cookie params needed
```

## Services Inventory (31 total)

### SET Services (20)

| # | Service | Module | Endpoint Pattern | Key Data |
|---|---|---|---|---|
| 1 | Stock List | `list.py` | `/api/set/stock/list` | All SET/MAI stocks, filter by market/industry/symbol; **index-membership enrichment** per stock (default on, `include_indices=False` to skip; `filter_by_index()`) |
| 2 | Highlight Data | `stock/highlight_data.py` | `/api/set/stock/{sym}/highlight-data` | P/E, P/B, market cap, beta, dividends, 52-wk range, NVDR |
| 3 | Stock Profile | `stock/profile_stock.py` | `/api/set/stock/{sym}/profile` | Listing details, IPO, sector, foreign limits, ISIN, warrants |
| 4 | Company Profile | `stock/profile_company.py` | `/api/set/company/{sym}/profile` | ESG rating, CG score, auditors, management, capital structure |
| 5 | Corporate Actions | `stock/corporate_action.py` | `/api/set/stock/{sym}/corporate-action` | Dividends (XD), meetings (XM/AGM/EGM), payment dates |
| 6 | Shareholders | `stock/shareholder.py` | `/api/set/stock/{sym}/shareholder` | Major holders, free float %, ownership distribution |
| 7 | NVDR Holders | `stock/nvdr_holder.py` | `/api/set/stock/{sym}/nvdr-holder` | NVDR ownership, Thai vs foreign holders |
| 8 | Board of Directors | `stock/board_of_director.py` | `/api/set/company/{sym}/board-of-director` | Directors, positions (Chairman, CEO, Independent) |
| 9 | Trading Statistics | `stock/trading_stat.py` | `/api/set/factsheet/{sym}/trading-stat` | 30+ fields: price/volume/valuation/beta, 5 periods (YTD-1Y) |
| 10 | Price Performance | `stock/price_performance.py` | `/api/set/factsheet/{sym}/price-performance` | Stock vs sector vs market (5D/1M/3M/6M/YTD), P/E, P/B |
| 11 | Financial Statements | `stock/financial/financial.py` | `/api/set/factsheet/{sym}/financialstatement` | Balance sheet, income, cash flow (multi-period, en/th) |
| 12 | Earnings Call (Opportunity Day) | `earnings_call.py` | `POST api.lcp.setgroup.or.th/.../investor/search/archive` (+ `GET /investor/vdo/{id}`, `/investor/filter/*`) | OPPDAY calendar (symbol, company, date, clip duration, YouTube URL); concurrent `fetch_all`/`get_all_earnings_calls` (+ optional `tqdm` progress); detail-by-id (`get_earnings_call_detail`); 7 filter helpers; pandas `to_dataframe()`; **Thai YouTube transcripts** for AI (`fetch_transcripts` / `get_earnings_call_transcript` / `fetch_youtube_transcript`, `EarningsCallItem.transcript`); stateless host (no SessionManager); optional extras: `dataframe` (pandas) / `progress` (tqdm) / `transcript` (youtube-transcript-api) |
| 13 | Chart Quotation / Latest Price | `stock/chart_quotation.py` | `/api/set/stock/{sym}/chart-quotation` | Intraday/historical per-minute series (price/volume/value/%chg, intermissions, prior close); **latest *traded* price relative to now** — `get_latest_price()` (→ `Quotation`), model `get_latest_quotation()`/`get_latest_price()` (→ float, `prior` fallback); skips null future/lunch/no-trade buckets; Asia/Bangkok tz-safe `as_of`; hyphen-safe symbols (`JAS-W4`) |
| 14 | Latest Historical Trading | `stock/latest_historical_trading.py` | `/api/set/stock/{sym}/latest-historical-trading` | Latest trading-day summary: OHLCV, change/%change, and valuation metrics |
| 15 | Market Index | `index/{list,info,composition,chart_quotation,index}.py` | `/api/set/index/list`, `/api/set/index/info/list`, `/api/set/index/{sym}/info`, `/api/set/index/{sym}/composition`, `/api/set/index/{sym}/chart-quotation` | 55-index directory (INDEX/INDUSTRY/SECTOR levels; mai industries use `-m` query symbols); page-header quotes (last/chg/%chg/OHLC/vol/value/marketStatus/tz-aware timestamp); constituents w/ full quote rows incl. bid/offer (string prices coerced); `SetIndex` facade + `get_index_latest_price()` (reuses stock ChartQuotation); index symbols keep casing (`sSET`, `AGRO-m`); `SET`/`mai` have no composition (404 w/ helpful error). |
| 16 | News | `news.py` | `/api/set/news/search` | Company news/disclosures for **all stocks** in one call (default `sourceId=company`, latest-trading-day window); filters: `symbol`, `fromDate`/`toDate` (**dd/MM/yyyy only** — ISO → HTTP 400; validated eagerly via `InvalidDateError`), `keyword`, `source_id` (`None` = all sources; unrecognized values silently ignored by the API), en/th; helpers `count`/`filter_today()`/`filter_by_tag()`/`filter_by_symbol()`; `Stock.get_news()` accessor; no pagination — keep date windows modest. **Detail (0.30.0):** `GET /api/set/news/{id}/detail?symbol=&lang=` → `get_news_detail(item_or_id)` → `NewsDetail` with the attachment's `download_url` + computed `file_path` (unknown id → `NewsNotFoundError`) |
| 17 | Market Holidays | `holiday.py` | `/api/cms/v1/holidays/year/{year}` | Official SET market-closure calendar for a year (en/th): tz-aware `+07:00` dates + verbatim descriptions (trailing `" *"` = SET footnote, never stripped). `HolidayCalendar` container with `count`/`dates`/`is_holiday()`/`get_holiday()`/`filter_by_month()`/`next_holiday()`; `year=None` → current **Asia/Bangkok** year. **Only the current year is served** (2024/2025/2027/2028 → HTTP 401); 401 is the endpoint's *only* failure code and also fires transiently, so the service retries 401/403/429 via `FetcherConfig.max_retries`/`retry_delay`. Holidays only — **weekends are not in the payload** |

| 18 | DR Profile | `stock/profile_dr.py` | `/api/set/dr/{sym}/profile` | Depositary Receipt details: issuer, underlying (symbol/name/exchange/url), conversion ratio (verbatim `"2,000 : 1"`), `fractionalTrade` (DRx), trading session, and the two "Indicative Price" fields SET publishes, returned verbatim and never requested: `indicativePriceSymbol` (the expression, e.g. `NASDAQ:GOOG*FX_IDC:USDTHB/2000.0`; sometimes null) + `indicativePriceUrl` (an external chart link; the expression is recoverable from its `symbol` query param via `DrProfile.indicative_expression`). Non-DR symbols → 404 `Invalid DR` → `SymbolNotFoundError` w/ **no** suggestion. `Stock.get_dr_profile()` (cached per lang). **A DR's price is its SET trade** (`get_latest_price()`/`get_info()`); there is no indicative-price service since 2.0.0 |
| 19 | Analyst Consensus (IAA) | `stock/analyst_consensus.py` | `GET www.settrade.com/api/set-fund/consensus/stock/{sym}/consensus`; `GET .../consensus/stock/overall?lang=&symbol=` | Broker research consensus — the data behind the `tableAnalystConcensus` table on Settrade's quote page (a Nuxt SPA, so this calls the JSON its bundle calls; **no HTML parsing**). Returns four aggregate rows (`average`/`median`/`high`/`low` as `ConsensusStatistic`, labelled by payload key) + one `AnalystConsensusRow` per covering broker (analyst, recommend, target price, EPS/net-profit/PE/PBV/div forecasts, `last_research_url` = **the research PDF**). **Two DataFrames**: `stats_to_dataframe()` (aggregates) and `to_dataframe()` (brokers) — or `get_analyst_consensus_dataframes()` for both; year-agnostic column names with the years in `df.attrs`. Second endpoint = buy/hold/sell summary (`ConsensusOverallResponse`); **omit the symbol → every covered SET stock in one request** (a market-wide screener). `Stock.get_analyst_consensus()` (cached) / `get_consensus_overall()`. Uses `SessionManager(warmup_site="settrade")` |
| 20 | Stock Info (quote block + trading signs) | `stock/info.py` | `/api/set/stock/{sym}/info` | The quote-page header payload, and the **only** source of a symbol's trading `sign` (`SP`/`NC`/`NP`/`CB`/`CS`/`CC`/`XD`…) — the stock list has no sign field and index compositions cover common stocks only. Serves **every** security type (stocks, `-F`/`-P`/`-Q`, warrants, DWs, DRs, ETFs, unit trusts) with type-specific fields null where they do not apply: price/OHLC, floor/ceiling, best bid/offer (HTTP gives the **best level only**), market status, par/tick/52-wk, underlying, exercise terms + `ttm`/moneyness (warrants/DWs), nested `inav` (ETFs), and the valuation block. Signs arrive **comma-separated in one string** (`"SP, CB, CS, CC"`) — computed fields `signs`/`is_suspended` (they survive `model_dump()`), plus `has_sign()`, `best_bid`/`best_offer`, `asset_type`, and the `parse_signs()` helper. `Stock.get_info()` / `get_signs()` / `is_suspended()` (never cached — live state). **No `lang` argument** (the endpoint has no language dimension).

### AssetType classification (`asset_type.py`)

`AssetType` StrEnum + `AssetType.from_security_type(code)` map SET's `securityType` codes to friendly types (live-probed 2026-08-03): `S`→stock (930), `F`→stock_foreign (864), `P`→preferred_stock (8), `Q`→preferred_stock_foreign (8), `W`→warrant (85), `V`→dw (1651), `L`→etf (13), `U`→unit_trust (2), `X`→dr (493); anything else → `unknown` (never raises). Exposed as `StockProfile.asset_type` / `StockSymbol.asset_type` properties, `StockListResponse.filter_by_asset_type()`, and `Stock.get_asset_type()` (one profile fetch, cached per instance). **No `BOND` member** — bonds do not appear in SET's stock APIs.

### TFEX Services (3)

| # | Service | Module | Endpoint Pattern | Key Data |
|---|---|---|---|---|
| 1 | Series List | `list.py` | `/api/set/tfex/series/list` | Futures/options, 8 filter methods, contract details |
| 2 | Trading Statistics | `trading_statistics.py` | `/api/set/tfex/series/{sym}/trading-statistics` | Settlement, margin (IM/MM), theoretical price, days to maturity |
| 3 | Underlying Price | `underlying_price.py` | `/api/set/tfex/series/{sym}/underlying-price` | Underlying instrument price (SET50 index spot for index futures/options): last/prior/high/low, change, total volume/value, P/E, P/BV |

### SEC Services (2)

Host is **`market.sec.or.th`** (the Thai SEC IDISC system), NOT set.or.th — a separate top-level package `services/sec/`.

| # | Service | Module | Endpoint Pattern | Key Data |
|---|---|---|---|---|
| 1 | SEC Documents | `sec/{company,financial_report,download,sec}.py` | `POST /public/idisc/api/company/valuebyuniqueId`; `GET`/`POST /public/idisc/{lang}/FinancialReport/{FS\|R561\|R562\|KFR}`; `GET /public/idisc/{lang}/ViewMore/{slug}`; `GET /public/idisc/Download?FILEID=`; `GET /ipos/Common/IPOSGetFile.aspx?id=`; `GET /public/idisc/Views/FinancialStatementDownload?query=`; `GET /public/idisc/views/viewdoc?TransId=` | List + download **raw disclosure documents** for any issuer across 5 categories (`DocumentCategory`: financial_statement/form_56_1/form_56_2/key_financial_ratio/mda). Company resolver (`resolve_company` → 10-digit uniqueIDReference); listing replays the ASP.NET WebForms search (GET `__VIEWSTATE` → form POST → stdlib HTML-table parse), follows ViewMore for complete large sections; downloads return raw bytes (`DownloadedFile.save()`), concurrent `download_all`, soft-404 detection (dead links = HTML "file not found" under HTTP 200 → `FetchError`); **a failing download falls back to SET's identical copy** at the same path (`dat/news/`, `dat/f56/`; `DownloadedFile.source == "set_weblink"`, `set_fallback=False` to opt out; 0.29.0). Listing returns a **`SecDocumentList`** (since 0.24.0 a **Pydantic model** `{documents, accounting, reported_counts}` that still iterates/indexes/slices like the list it was — but `isinstance(x, list)` is now `False`) with `years_by_category()`/`available_years()`/`filter(category=,year=)`/`categories()`/`summary()` helpers — pass a **wide** date window to see full year history. `SecCompany("CPALL")` facade; `get_sec_documents()`/`download_sec_document(s)()`. dd/mm/yyyy dates. Stateless host (no SessionManager). **Bilingual** — `lang="th"` returns the Thai-language filing documents (different files from the English ones), with Buddhist-era years/dates normalized to C.E. in the model; free-text cells stay in the page's language. `SecDocumentList.reported_counts`/`completeness()` carry what the site said each section holds, and an unclassifiable page raises `ParseError` instead of returning `[]`. **Row/column accounting** (`docs.accounting`: `no_link`/`placeholders`/`navigation`/`unmapped_headers`/`unverifiable_sections`/`by_category`, computed totals) makes every drop visible in the return value; a **total** loss raises `IncompleteListingError`, a partial one warns; a section whose ViewMore page failed lands on `accounting.degraded_sections` and sets `has_losses`. `download_all` returns a `DownloadResult` (a Pydantic model `{files, failed, requested}` + computed `is_complete`) carrying `.failed`. **Transport guards** on every listing leg (non-2xx → `HTTPStatusError`, non-listing body → `ParseError`); **per-code isolation** so one failing `ddlReportType` keeps its siblings' documents and records a `CodeFailure` on `accounting.failed_codes`. |
| 2 | Executive Trades (Form 59, แบบ 59) | `sec/executive_trades.py` | `GET /public/idisc/{lang}/ViewMore/r59-2?[UniqueIdReference=]&DateType=1\|2&DateFrom=yyyyMMdd&DateTo=yyyyMMdd`; `POST /r59/publicapi/report` `{BatchNo, Lang}` | Directors'/executives' reported trades: `get_executive_trades()` (default = **received by SEC today**, Asia/Bangkok; `symbol` resolved strictly; `date_type` `received`/`transaction`; ranges split into ≤ 366-day windows) → `ExecutiveTradeList` of `ExecutiveTrade` (reporter vs executor, verbatim `method` + normalised `side`, `price` **rounded** (3 dp; 2 dp on older rows), `is_revoked`, `duplicate_of`, link ids). Count verified per response (a short page raises `ParseError`); undated ViewMore refused (it is the whole 70 MB database). `economic_trades()` drops revoked + duplicate rows; `to_table()` = the agreed Thai rendering; `to_dataframe()`. **Detail**: `get_executive_trade_report(batch_no)` → `ExecutiveTradeReport` (position, `submitted_at`, every transaction with holdings before/after, full-precision `avg_price`, channel/broker, counterparty, `record_status`, `holding_consistent`); `with_details=True` enriches the listing (one POST per distinct batch, cap 100, failures on `detail_failures`, duplicates then decided by holdings). Stateless host. |

### Bank of Thailand Services (6), new in 1.0.0

Host is **`gateway.api.bot.or.th`** (the Bank of Thailand's API gateway), a top-level package `services/bot/`. **Each user brings their own free tokens**, one per product, from https://portal.api.bot.or.th; settfex only connects. Token order: `token=` argument → the product's env var (`BANK_OF_THAILAND_TOKEN_<PRODUCT>`) → `BANK_OF_THAILAND_TOKEN` → the same names in `.env` (cwd; `env_file=None` skips it). Header `Authorization: <token>`. Stateless (`use_session=False`). All 32 operations live-verified 2026-11-23 against the 17 official OpenAPI documents (see the BOT gotchas for where the docs are wrong). Every value arrives as a STRING and a missing one as `""` (models: `float | None`). Responses are `BotReport[Row]` (`api`, `timestamp`, optional `header: ReportHeader`, `rows`, computed `has_values`); each service also has `fetch_raw(path, params)`.

| # | Product (token var suffix; limit) | Module | Endpoints | Key Data |
|---|---|---|---|---|
| 1 | Interest Rates (`_INTEREST_RATES`; 200/h) | `bot/interest_rates.py` | `PolicyRate/v3/policy_rate/`; `BIBOR/v2/{bibor_rate,bibor_avg_rate}/`; `DepositRate/v2/{deposit_rate,avg_deposit_rate}/`; `LoanRate/v2/{loan_rate,avg_loan_rate}/`; `Stat-InterbankTransactionRate/v2/INTRBNK_TXN_RATE/`; `Stat-{ExternalInterestRate/v2/EXT_INT_RATE,SpotRate/v2/SPOTRATE,SwapPoint/v2/SWAPPOINT,ThaiBahtImpliedInterestRate/v2/THB_IMPL_INT_RATE}/` | `get_policy_rate()` (1.00, MPC text); `get_bibor()` (average, or per bank); `get_deposit_rates()`/`get_loan_rates()` (per bank, or ranges/averages); `get_interbank_rates()`; service methods for the four tables **empty since 2024-12-27** |
| 2 | Statistics (`_STATISTICS`; 2000/h) | `bot/statistics.py` | `categorylist/{category_list,series_list}/`; `search-series/`; `observations/` | 403 categories; any series (THOR daily, THOR averages, monthly government T-bill/bond yields, ...): `get_stat_observations(code, start)`; `KNOWN_SERIES` |
| 3 | Exchange Rates (`_EXCHANGE_RATES`; 200/h) | `bot/exchange_rates.py` | `Stat-ExchangeRate/v2/{DAILY,MONTHLY,QUARTERLY,ANNUAL}_AVG_EXG_RATE/`; `Stat-ReferenceRate/v2/{...}_REF_RATE/` | `get_exchange_rates(frequency, start, end, currency=)`, `get_reference_rates()` (THB/USD); periods `YYYY-MM-DD`/`YYYY-MM`/`YYYY-QN`/`YYYY` |
| 4 | Debt Securities Auction (`_DEBT_SECURITIES_AUCTION`; 200/h) | `bot/debt_securities.py` | `BondAuction/bond_auction_v2/` | `get_bond_auction_results()`: yields, amounts, bid coverage; `coupon_rate` is text |
| 5 | Others (`_OTHERS`; 100/h) | `bot/holidays.py` | `financial-institutions-holidays/?year=` | `get_financial_institution_holidays(year)`: **bank** holidays, not SET's calendar |
| 6 | License Check (`_LICENSE_CHECK`; 100/h) | `bot/license_check.py` | `BotLicenseCheckAPI/{SearchAuthorized,AuthorizedDetail,License}` | `search_licensed_entities()`, `get_licensed_entity()`, `get_license_document()` (a PDF) |

### Unified BankOfThailand Class (`bot/bank_of_thailand.py`)
```python
bot = BankOfThailand()                                   # tokens from env / .env, per product
rate = await bot.interest_rates.fetch_policy_rate()      # PolicyRate(rate=1.0, ...)
bibor = await bot.interest_rates.fetch_bibor_average("2026-11-16", "2026-11-20")
thor = await bot.statistics.fetch_observations(KNOWN_SERIES["thor"], "2026-11-01")
fx = await bot.exchange_rates.fetch_exchange_rates("monthly", "2026-08", "2026-10", currency="USD")
```

### Unified Stock Class (`stock/stock.py`)
Single entry point for SET stock data — initialize with symbol, access all services via lazy-init properties:
```python
stock = Stock("CPALL")
highlight = await stock.get_highlight_data()
profile = await stock.get_profile()
latest = await stock.get_latest_price()    # latest traded price vs now (DRs too: their SET trade)
news = await stock.get_news()              # company news/disclosures for this symbol
info = await stock.get_info()              # live quote block: sign, price, depth (never cached)
signs = await stock.get_signs()            # ['SP', 'NC'] — trading signs, any security type
halted = await stock.is_suspended()        # True when the SP sign is active
asset = await stock.get_asset_type()       # AssetType: stock/etf/dr/dw/warrant/... (cached)
iaa = await stock.get_analyst_consensus()  # broker targets + research PDFs (cached; settrade.com)
rec = await stock.get_consensus_overall()  # buy/hold/sell counts (live last_price, not cached)
# DR symbols only (e.g. Stock("GOOG80")):
dr = await stock.get_dr_profile()          # issuer/underlying/ratio, as SET publishes them (cached)
```
Not every service has a `Stock` accessor yet — financial statements, trading stats, price
performance, corporate actions, NVDR holders and the board list are reached through their
module-level `get_*()` functions (e.g. `await get_balance_sheet("CPALL")`).

### Unified SetIndex Class (`index/index.py`)
Same pattern for market indices:
```python
index = SetIndex("SET50")
info = await index.get_info()                  # last/chg/OHLC/vol/value/status
constituents = await index.get_constituents()  # 50 stocks w/ quote rows
latest = await index.get_latest_price()        # latest traded index value vs now
```

### Unified SecCompany Class (`sec/sec.py`)
Entry point for an issuer's SEC disclosure documents (host `market.sec.or.th`):
```python
sec = SecCompany("CPALL")
docs = await sec.list_documents(from_date="01/01/2010", to_date="31/12/2026")  # wide = full history
print(docs.summary())                       # available years per category
subset = docs.filter(category="form_56_1")  # SecDocumentList subset
files = await sec.download_all(subset, dest_dir="./out")  # concurrent; pass `docs` for everything
```

## API Design Principles

1. **Consistency**: SET and TFEX services follow identical patterns
2. **Simplicity**: Simple, intuitive APIs; one-line convenience functions
3. **Async-first**: async/await for all I/O operations
4. **Error Handling**: Clear, informative error messages
5. **Validation**: Pydantic models for all inputs and outputs
6. **Documentation**: All public APIs well-documented

## Key Technical Decisions

| Area | Choice | Reason |
|---|---|---|
| HTTP client | `curl_cffi` | Browser impersonation for bot detection bypass |
| Logging | `loguru` | Colored output, auto-rotation, better exception traces |
| Validation | Pydantic | Full type safety with runtime validation |
| Async | `asyncio.to_thread` | Wraps sync curl_cffi for async compatibility |
| Session mgmt | `SessionManager` | 25x speedup via cookie warming + caching; an accepted session is kept until refused (2.2.0) |
| Pace | `utils/_pacing.py` | ≤ 2 requests/s to each of SET, TFEX, Settrade, process-wide (2.2.0) |
| Build | `uv` (pyproject.toml) | Fast dependency resolution |
| Lint | Ruff + mypy strict | Modern, fast tooling |

## Deprecation policy (from 0.24.0)

**Scope: the public contract.** Signatures, types, return semantics, exception semantics, and
documented behaviour callers depend on. Anything in that set that is **removed or changed** emits a
`DeprecationWarning` for **at least one full minor release** first, naming the replacement and the
release it will change in.

**Not in scope: internal resilience settings.** Retry counts, backoff schedules, pacing, timeouts.
These are implementation, not contract — a caller cannot depend on *how many times* we retry, only
on what we eventually raise. Change them under **Fixed** or **Changed** with the rationale, no
warning period. (0.24.1 is the worked example: the holiday 401 retry was removed outright, because
the endpoint degrades under polling and the ladder lowered the odds of its own next attempt. The
raised type and status were unchanged, so nothing a caller could catch behaved differently — only
the latency.)

**Additive, not a change: raising a strict subclass of the previously raised exception, keeping
every documented attribute.** Every `except` a caller wrote still catches it, and every attribute
they read is still there. (Adopted 2026-09-23 for 0.25.0: an unknown analyst-consensus symbol
became a `SymbolNotFoundError` where it was a plain `FetchError`, and a WAF block page became a
`BlockedError` where it was a `ResponseParseError`.) The one test that pins an *exact* type
(`type(e) is FetchError`) is the thing that changes. Narrowing the other way — a raise that some
existing `except` stops catching — is a change and needs the warning period.

0.24.0 is the last release exempt: its breaks are the ones the fault-injection audit forced, and
they are documented in the CHANGELOG's **Data completeness advisory** and **Migration** sections
instead. Everything after it gets the warning period.

**How a deprecation is declared (since 0.25.0): `settfex/deprecations.py`, and nowhere else.**
Register a `Deprecation` in `DEPRECATIONS` (what changes, the replacement, `since`, `changes_in`)
and emit it with `warn_deprecated(id)` — the only `warnings.warn` in the package, enforced by
`tests/test_deprecations.py`, which also triggers every entry and fails once the installed version
reaches an entry's `changes_in`. The L1 golden (`tests/golden/api_surface.json`, format 2) records
the registry **by content** in a top-level `deprecations` list, so *removing a warning* is a golden
diff someone has to review. That is what stops a deprecation being announced and then quietly
skipped. (Until 0.25.0 this paragraph claimed the golden already recorded warnings. It did not —
the generator recorded none, and no warning existed yet to notice.)

## Dependency policy

How dependencies are constrained, upgraded, and verified. (Established with the 0.19.2
dependency refresh; the enforcement tests it references live in `tests/`.)

- **Constraint style:** `>=` floors only, no upper caps. A floor is raised ONLY for a proven
  incompatibility with the old bound; a cap is added ONLY with evidence that the next major
  breaks settfex (justify either in `CHANGELOG.md`). Upgrades move `uv.lock`, not the floors.
- **Cadence & detection:** Dependabot proposes bumps weekly; the `dependency-drift.yml`
  workflow posts a monthly whole-picture outdated report as a standing issue. `uv lock --check`
  in CI fails any commit whose lock is stale vs `pyproject.toml`. **Dependabot alerts and
  security updates are ON (since 2026-11-03, operator-approved).** Before that only version
  updates ran, and advisories surfaced only through pip-audit. The dependency graph reads the
  whole `uv.lock`, extras included (190 packages, tornado among them), so an alert can fire for a
  package only the `examples` extra pulls in. Security-update PRs arrive outside the Monday batch.
- **Merging several Dependabot lock PRs:** they merge as TEXT without conflicting (each makes the
  same header edit) and Dependabot never rebases after a sibling lands, so the combined
  `uv.lock` on main is a state no single PR's CI tested. Merge them all into a temporary branch
  first, run the full gates plus `pip-audit` over every extra (and smoke-test the `examples`
  extra, which CI never installs), then merge on GitHub in the same order and confirm main's
  `uv.lock` blob equals the tested one (`git rev-parse <ref>:uv.lock`). Ask Dependabot to rebase
  (`@dependabot rebase`) any PR whose base predates a lock change. Dependabot's uv also rewrites
  the lock header from `revision = 3` to `5`; uv 0.12.17 reads both. (Done this way for
  #160/#162/#169-#172 on 2026-11-03; learned from the tvkit repo.)
- **Upgrade protocol:** one package per commit — `uv lock --upgrade-package <name>==<target>`,
  then the full gates (`pytest`, `ruff check`, `ruff format --check`, `mypy settfex/`); the lock
  diff must move only the named package + its dependency closure, enumerated in the commit body.
  Never batch a major bump with anything else. Read the upstream release notes before bumping.
- **Backward compatibility = 4 levels, all enforced:**
  - **L1 API surface** — no removed/renamed exports, changed signatures, or changed exception
    MROs. Enforced by `tests/test_public_api_surface.py` vs `tests/golden/api_surface.json`.
  - **L2 resolution** — `requires-python >= 3.11` and dependency floors unchanged.
  - **L3 behavior** — Pydantic field names/types/optionality/aliases and
    `model_dump(mode="json")` output unchanged. Enforced by `tests/test_model_contract.py`
    vs `tests/golden/model_contract/`.
  - **L4 runtime** — live SET/TFEX calls still succeed (the Bank of Thailand probes run only when
    `BANK_OF_THAILAND_TOKEN*` tokens are set, and are skipped otherwise):
    `uv run pytest -m integration --no-cov`. Set `SETTFEX_LIVE_BUDGET=N` to cap request
    attempts (`tests/integration/conftest.py` refuses attempt N+1; session warmups are not
    counted). The weekly `.github/workflows/live-smoke.yml` runs the same probes on a Thailand
    self-hosted runner, but it is **inert** until a runner labelled `thailand` is registered and
    the repo variable `LIVE_SMOKE_ENABLED` is `true`. Read its header before enabling it: the home
    egress IP is shared with production capture, and the repo is public.
- **curl_cffi bumps REQUIRE the live-probe protocol** — a green unit suite is not evidence
  (HTTP is mocked; the failure mode is a TLS-fingerprint/impersonate change that only the real
  Incapsula origins can reveal). Run the integration probes before and after with
  `SETTFEX_PROBE_DIR=tmp/live_{before,after} SETTFEX_PROBE_CLEAR_CACHE=1` and diff the shapes;
  `tests/test_impersonate_target.py` additionally pins every shipped impersonate default to the
  installed curl_cffi's accepted-target enumeration.
  - **Reading the diff (learned the hard way on 0.16.3, 2026-09-19):** diff the **shapes** — added
    or removed fields, and fields that newly went null. On a **closed market** (any weekend or Thai
    holiday) SET serves a *frozen* snapshot, so the before/after payloads come back **byte-identical
    in value**, `marketDateTime` included. That looks exactly like a cache replay and is not one —
    do not conclude either "clean" or "broken" from value equality. Likewise a big runtime drop
    between the two runs (18 s → 3 s was observed) is Python bytecode warmup after `uv sync`, not
    the network.
  - **The decisive check is a cold-cache fetch, not the probe diff.** `SETTFEX_PROBE_CLEAR_CACHE=1`
    clears the SessionManager singletons and the on-disk cache, but nothing in the probe output
    *proves* it did. Confirm separately: `rm -rf ~/.settfex/cache`, then one live `get_*()` call. If
    it returns 200, a genuinely fresh TLS handshake was accepted by Incapsula with no cached cookie
    to hide behind — that, not the shape diff, is what clears a fingerprint change. (0.16.3 shipped
    one: upstream PR #833, *"fix tls_signed_cert_timestamps not applied"*.)
  - `test_live_set_holidays` fails transiently with a bare HTTP 401 by design (see the holiday
    gotchas below) — re-run it alone before reading it as a curl_cffi regression.
- **Golden files are gates, not fixtures:** never regenerate `tests/golden/**` to make a
  dependency bump pass — a diff there IS the finding. Regenerate only for an intended, reviewed
  surface/behavior change (`--regen` entry points in the two test modules).
- **Hand-pinned, Dependabot-invisible spots:** the setup-uv `version:` input (all workflows),
  ruff (server-side-ignored; bump lock + `.pre-commit-config.yaml` rev in lockstep, keep
  `extend-exclude = ["*.md"]`), and **the build backend, `hatchling==X` in `[build-system]`**
  (pinned 2026-11-30 at 1.33.0, the version that built 1.0.0; when bumping it, build and compare
  the wheel's file list with the last release). The monthly drift report watches all of them: it compares the uv
  pin against the latest uv release, reports ruff staleness in the outdated table, and checks
  that the lock and the pre-commit rev still agree. (Until 2026-09-19 it only *said* it watched
  the uv pin — it printed the pin as a hardcoded literal and compared it to nothing, which is
  how 0.11.33 sat 53 days behind uv 0.12.)

## Target Users

- Python developers building trading applications
- Financial analysts needing Thailand market data
- Quantitative researchers and data scientists
- Automated trading system developers

## Important Notes

- This library is **not officially affiliated** with SET or TFEX
- Always respect API rate limits and terms of service
- The `curl_cffi` browser impersonation and `SessionManager` cookie caching exist to access **public** market data reliably and to **reduce** request volume (session/cookie caching yields ~25× fewer requests) — not to evade rate limits or terms of service. Continue to respect both.
- Handle sensitive data (API keys, credentials) securely
- Never commit credentials or API keys to version control

## Release History

See [`CHANGELOG.md`](CHANGELOG.md) for the full, versioned release history — this project follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) and [Semantic Versioning](https://semver.org/). `CHANGELOG.md` is the single source of truth; do not maintain a parallel change log here.

## Future Enhancements (Ideas)

- WebSocket support for real-time streaming
- Data caching mechanisms
- CLI tool for quick data queries
- pandas/polars integration
- Historical data export (CSV, Parquet)

## When Working on This Project

1. **Read First**: Check existing code patterns before implementing
2. **Test**: Write tests before or alongside code
3. **Document**: Update docs when adding features
4. **Consistency**: Follow existing patterns and naming conventions
5. **Type Safety**: Always use type hints
6. **Ask Questions**: If unclear about architecture, ask for clarification

## Contact & Resources

- **Calling** the library from an AI agent: [`AGENTS.md`](AGENTS.md) — service map, the `get_*()`
  contract, and the traps that produce wrong answers. This file (`CLAUDE.md`) covers **changing**
  the library; keep the two in sync when a service is added or a gotcha is found.
- Documentation: `docs/` directory
- Issues: GitHub Issues
- License: MIT

## Known Gotchas

- **Index API query param:** the SET *index* endpoints (`/api/set/index/...`) use `?language=`, whereas the SET *stock* endpoints use `?lang=`. Passing the wrong one silently returns the wrong-language payload instead of erroring.
- **No composition for whole-market indices:** `SET` and `mai` have no `/composition` endpoint (the API returns HTTP 404) — query a sub-index (e.g. `SET50`), a sector, or an industry instead. The service raises with a helpful message.
- **SET's stock chart endpoint serves at most ONE YEAR — `3Y`/`5Y`/`MAX` answer HTTP 400 (live 2026-12-02):** ADVANC in a fresh session: `1M` and `1Y` → 200, `3Y`, `5Y`, `MAX` → 400 (`FetchError`), so it is not a cookie problem. `1Y` = ~241 points, one per trading day, `price` = the daily close (matched SET's official prior close), daily `volume`/`value`, no OHLC. `PeriodType` still lists the long values (narrowing it is an API change, the operator's call). Untested: `5D`/`3M`/`6M` and the INDEX endpoint's long periods. Do not promise multi-year daily history from SET (asked 2026-12-02 for a ~2005-depth dividend study — not available here). Two more traps on daily periods (live payload captured 2026-12-02 15:03:35 ICT, pinned in `test_chart_quotation.py`): SET sends `"intermissions": null`, which broke the TYPED call until 2.0.1 (`ChartQuotation._null_list_is_empty` now reads null as `[]`); and `change`/`percentChange` are measured against the window's `prior`, NOT day over day (336 − 313 = 23 on two consecutive days).
- **Two distinct `chart_quotation.py` modules:** `services/set/stock/chart_quotation.py` (per-stock) and `services/set/index/chart_quotation.py` (per-index) are different files — don't conflate them.
- **Company-profile management `startDate` can be null:** SET reports a vacant/undisclosed executive seat with `"startDate": null` and an empty `name` (e.g. `VIBE`) — `Management.start_date` is `datetime | None`; guard before calling `.strftime()` on it.
- **News API date format (dd/MM/yyyy ONLY):** `fromDate`/`toDate` on `/api/set/news/search` reject ISO `yyyy-MM-dd` with an opaque HTTP 400. The news service converts `datetime.date`/`datetime` objects automatically and validates strings eagerly, raising `InvalidDateError` before any request is made.
- **News API `sourceId` is not validated:** any value other than `company` (including empty) is silently ignored and returns ALL sources (a superset incl. TFEX rows and `set-releases` items). `source_id=None` is the intended all-sources switch; `"company"` is the only verified filter value — the service logs a warning for unverified values.
- **The news-DETAIL endpoint was found in the site's JS, not an index — and Thai/English are SEPARATE items (0.30.0):** `/api/set/news/{id}/detail` appears only in SET's bundle (`getNewsDetail`: `"/api/set/news/".concat(t.id,"/detail")`, params `symbol` + `lang`); the newsdetails page is server-rendered, so a browser never shows the call, and its HTML state carries minified JS references (`symbol:gQ`) — never scrape it, use the JSON. Live 2026-11-20: `symbol` is optional; an unknown id → HTTP 404 `{"message": "Invalid News [<id>] "}` → `NewsNotFoundError` (a `FetchError` + `NotFoundError`, deliberately NOT `SymbolNotFoundError` — the suggester has nothing to say about an id); the id is validated as digits because it goes into the URL path. CPALL Q3/2569: the TH item (`…7301`) links `…T.zip` and the EN item (`…7510`) `…E.zip`, both stamped 17:00 while the files are stamped 13:28; the MD&A item carries its PDF. `NewsDetail.file_path` = the `weblink.set.or.th` path = SEC's `FILEID` for a filing. ⚠️ **One statement can be POSTED TWICE** (a downstream archive, 8 of 8 ambiguous lookups, 2026-11-20/21): the re-post's headline ends `(Revised Notes)` or `(Edited …)`, both carry the `financial-statement` tag, and only one attachment is the filing (e.g. AIE `1167FIN131120261256497720E.zip` ↔ item `17945213222160`, 13:01, "(Revised Notes)"). So `filter_by_tag("financial-statement")` can return 2 items per company and language: match `file_path`, never position.
- **News API history is a rolling ~5-year window (1826 days):** the `/api/set/news/search` endpoint serves only the trailing **1826 days** (= 5 calendar years incl. the leap day) — live-probed 2026-07-20: `from_date` = today−1826d works, today−1827d and older → **HTTP 400**. The check is on `from_date` (the window's *start*); if it predates the cutoff the whole request 400s (it does **not** clip to the allowed range). This surfaces as `FetchError`, **not** `InvalidDateError` (the latter is only for malformed dd/MM/yyyy strings). The boundary is rolling — always `today − 1826 days`.
- **SEC service is a different host + HTML, not JSON:** `services/sec/` targets `market.sec.or.th` (Thai SEC IDISC), an ASP.NET WebForms app — NOT set.or.th. The document search has no JSON list endpoint; it is a form postback returning HTML tables that the service parses (stdlib `html.parser`). It reuses `AsyncDataFetcher` with `use_session=False` (stateless, like `earnings_call.py`); dates are **dd/mm/yyyy** (note: SET news is dd/MM/yyyy — same digits, but the SEC form is its own endpoint). Do not route SEC URLs through SessionManager (its auto-detect would mis-warm them as SET).
- **SEC VIEWSTATE tokens are mandatory and must be fresh:** the search POST must echo `__VIEWSTATE`/`__VIEWSTATEGENERATOR`/`__EVENTVALIDATION` scraped from a fresh GET of the same page. Omitting them does **not** error — it silently returns a wrong, broader result set (43 vs 7 rows in testing). `FinancialReportService` always GETs tokens immediately before each POST; no cookie/session binding is needed (cross-request works).
- **SEC downloads can be soft-404s (HTTP 200 + HTML):** a dead `Download?FILEID=` link returns an HTML page `ไม่พบไฟล์ที่ระบุ` ("file not found") under **HTTP 200**, notably for some recent `dat/annual/` (56-2) rows whose file actually lives under `dat/f56/`. `DocumentDownloadService.download` validates the content-type and raises instead of returning the garbage bytes; `download_all(..., continue_on_error=True)` skips such items. ⚠️ **Since 0.26.0 every "page instead of a file" is typed and carries the answer** (`_raise_for_non_document` in `download.py`): `BlockedError` (the WAF page, any status), `SoftNotFoundError` (the not-found rule), `UnexpectedPageError` (any other HTML, or HTML under a non-200) — all `FetchError`s, same messages as 0.25.0, each with status, headers minus credentials, the first 8 KB of body (`_page_evidence` in `parsing.py`, cap = the block detector's) and `elapsed_seconds`. **Earned 2026-09-29 by a downstream consumer:** four HTML answers in a row could not be told apart (block page = back off for days, error page = retry tomorrow) because the body was discarded; and **sixty soft-404s, ~38 s each against ~3 s, were all files that existed** — the rule matches the SEC's Thai text **or any "not found"** in the first 400 bytes (`SOFT_404_MARKERS`/`SOFT_404_WINDOW_BYTES`, `sec/constants.py`). That is why `SoftNotFoundError` is deliberately **not** a `NotFoundError` ("never retry" would be false). Known gap, on purpose: a 200 with **no** Content-Type that is not the block page still passes as a document — sniffing 200 bodies would change what is accepted. `FailedDownload.error_type` now names the subclass (was `"FetchError"`), and `.status_code` carries the status.
- **Holiday endpoint lives on a different path prefix:** `/api/cms/v1/holidays/year/{year}` is the **only** `/api/cms/v1/` endpoint in the package — everything else on `www.set.or.th` is under `/api/set/`. It takes `?lang=` (like stock/news), **not** `?language=` (like index).
- **The holiday endpoint serves ONLY the current year:** live-probed 2026-07-27 — with 2026 returning HTTP 200 on every interleaved control request, **2024, 2025, 2027 and 2028 all returned HTTP 401**. There is no history and no next-year lookahead, so this endpoint alone cannot back a multi-year trading calendar or a backtest.
- **HTTP 401 is the holiday endpoint's only failure code — and it is ambiguous:** an unrecognized `lang`, a missing `lang`, and an unserved year all return a bare `401` with an **empty body**, and so do valid requests *transiently*. Success degrades the harder you poll (~100% cold → ~35% after ~50 requests → ~12% after ~150), recovering on its own when left idle. `HolidayService` therefore retries 401/403/429 itself with exponential backoff (`FetcherConfig.max_retries`/`retry_delay`) — note `AsyncDataFetcher.fetch()` retries **exceptions only**, never a non-2xx status, so any other service is one flaky response away from a hard failure.
- **`get_holidays()`'s current-year 401 is INTERMITTENT, not persistent — ➡️ CORRECTED 2026-11-03; this answers "is the endpoint down?" (no: unreliable)** (issue #140 recorded it as PERSISTENT_401 from 2026-09-20; a downstream consumer's poller, running every 30 minutes, banked at least one successful response on every logged day from 2026-09-15 to 2026-11-02 (32 dates — first reported as 36, recounted by its owner; the 2026-10-13/16/23 closures have no log, so they carry no evidence either way) — with no fallback in that write path — and 3 of 3 calls on 2026-11-03 at ~16:58 ICT returned 2026's 20 holidays. Measured SINCE, by the same consumer with failures logged at INFO: measured 2026-11-04 19:20 → 2026-11-07 19:33 ICT on 0.26.3, one attempt per 30-minute poll: 13 of 145 attempts succeeded (9.0%), every typed failure was 401, at least 2 successes on every day, longest gap 17 h — so a single call succeeds about 1 time in 11, and only repeated polling makes the calendar reliable. Do NOT bring back a 401 retry on this alone: it multiplies load on an endpoint that degrades under polling, and daily freshness already holds (operator-facing recommendation, 2026-11-07). UNPROVEN: whether a warm cached cookie is what let the poller through while cold probes got 401.) The original record, kept as history — read "persistent" below as "seen repeatedly by settfex's probes": the endpoint answers **HTTP 401 for the CURRENT year** — and the current year is the only year it serves, so nothing is left that works. Re-tested 2026-09-21 at 17:05 and 17:10 ICT after a >24-hour cooldown: both 401, which is what separates a change from this endpoint's documented transient 401. Not a client regression — identical on 0.23.0 and 0.24.0rc1, four runs, runtimes within 1.3 s. ⚠️ **401 is no longer retried (0.24.1).** It was, because 401 is also the transient code — but this endpoint *degrades under polling* (~100% cold → ~35% after ~50 requests → ~12% after ~150), so the ladder lowered the odds of its own next attempt while costing ~128 s per call. `403`/`429` are still retried. The raised type is unchanged (`FetchError`, `status_code=401`), so this stayed a patch.
- **`HolidayCalendar.is_holiday()` is not "is the market open":** the API returns published closures only, so weekends are absent and `is_holiday(saturday)` is `False`. It also expresses whole-day closures only — no field for partial sessions or altered hours. Weekend logic must live in the caller.
- **Do not enable `str_strip_whitespace` on `Holiday`:** unlike every other SET model, it is deliberately off — a trailing `" *"` in a description is a SET footnote marker for additional special closures and must survive verbatim (a test guards this).
- **SEC listings are BILINGUAL now, and the Thai page is not a translation of the English one:** `lang="th"` used to return an empty list for every issuer — `category_for_section` probed English substrings only, so every Thai heading fell through to `None` and `row_to_document` dropped the row at its first statement, with no exception, no warning and no DEBUG line (issue #123, fixed 2026-09-19). Classification and the header map are now bilingual and the Thai half is an exact **mirror** of the English half — same fields, no more and no fewer — so the same query in either language yields the same documents. Two live traps if you touch `_section_disposition`: (1) **order is load-bearing** — the Thai heading for statements *being revised* (`งบการเงินที่อยู่ระหว่างการแก้ไข`) **contains** the heading for financial statements (`งบการเงิน`) as a prefix, so the skip tokens must be tested first or every amended-statement section files under `FINANCIAL_STATEMENT`; (2) `รายละเอียด` is **one Thai word for three English headers** (Details/Link/Description) and appears **twice in one header row** on the ordered-to-amend table — all three are unmapped in English, so "no entry" is right in all three places. **Do not add it to `_HEADER_FIELD_MAP`.**
- **Thai SEC cells carry BUDDHIST-ERA years, and the conversion keys on the VALUE not on `lang`:** the Thai pages state `2568`/`30/06/2568`; `parse_year` and `parse_dmy_date` subtract 543 for any year `>= 2400` and normalize Thai numerals (`๒๕๖๘`) first. Keying on the requested language would be wrong — the **English** pages serve Thai cell values too (`งบรวม`, `3 เดือน`). This was *masked* before the fix: Thai rows died before their cells were read, so a partial fix (header map without era handling) would have turned an empty list into silent `2568 → 2568 CE` corruption, which is far harder to notice. **`parse_int` is deliberately left pure** — a `+543` rule hidden inside something named "parse_int" is a trap for the next caller. If another service ever needs B.E. handling, move `to_christian_year`/`normalize_thai_digits` to `settfex/utils/parsing.py`; SEC is the only consumer today.
- **`lang` selects the DOCUMENT language, not just the page's:** the Thai and English listings link to **different files** for the same filing — every MD&A pdf and most FS zips exist in both editions with distinct FILEIDs (generated seconds apart), while IPOS-hosted rows (`IPOSGetFile.aspx`) are shared. A cross-language `file_url` equality assertion is therefore wrong, and an archiver that switches to `lang="th"` downloads different artifacts (usually the point). Tests pin this so it is not "fixed".
- **~~`Receive Date` has no Thai mapping~~ — CLOSED 2026-09-21, the header was captured:** until then the corpus behind the Thai support was FS searches only, so the Thai spelling of the 56-1/56-2 `Receive Date` column was never observed and a guess was refused; a Thai 56-1/56-2 listing yielded `receive_date=None` while every other field populated — and for an annual report that is the only filing timestamp the model exposes (11 dates lost across 2 issuers × 2 forms). The header is `วันที่ได้รับข้อมูล`, observed 2026-09-21 in the **same column position** as the English one, and is mapped (issue #127 P4). Era handling already existed, so `12/03/2569` → `2026-03-12`, exactly what the English page yields. It does **not** collide with `วันที่` → `as_of`: the lookup is on the whole header, not a prefix.
- **An unclassifiable SEC page RAISES now (`ParseError`), where it used to return `[]`:** if a results page carries data rows and **none** of them maps to a known section, `_map_rows` raises `ParseError` (a `FetchError` subclass, so existing `except FetchError` handlers keep working) naming the unrecognised headings. Rows skipped *by design* (the revision-tracking sections) and pages with no rows at all still return `[]` and never raise — the raise keys on unrecognised headings, not on emptiness, which is what keeps a genuine "this issuer filed nothing" quiet. Partial losses log a `warning`; every page logs a `debug` breadcrumb with rows/mapped/skipped/no-link/unknown counts.
- **A SEC `FS` search returns three categories at once:** querying `ddlReportType=FS` returns financial statements **+** Key Financial Ratio **+** MD&A sections in one HTML response (each its own table); large sections truncate inline and expose a `ViewMore/{fs-norm|fs-kf|fs-mda}` link the listing follows (`follow_view_more=True`). MD&A rows use different columns (Date/Time/Heading/Link, no Name) — the mapper fills `company_name` from the resolved company as a fallback.
- **`DocumentCategory` is a `StrEnum`, deliberately — do not "restore" `(str, Enum)`:** ruff 0.15+ rejects the `(str, Enum)` pattern via `UP042`. As a `StrEnum`, `str(cat)` / `f"{cat}"` give the bare value (`"financial_statement"`), **not** `"DocumentCategory.FINANCIAL_STATEMENT"` — use `cat.name` or `repr(cat)` if you need the qualified form. Equality with the plain string, `.value`, JSON output and all `SecDocumentList` helpers are unaffected (tests guard this). Note `years_by_category()` keys on `.value` on purpose, which is why `summary()` never depended on the enum's `__str__`.
- **The uv version in CI is pinned by hand — Dependabot will not bump it:** all nine `astral-sh/setup-uv` steps (`ci.yml` ×2, `release.yml` ×2, `security.yml` ×2, `dependency-drift.yml` ×1, `pre-commit.yml` ×1, `live-smoke.yml` ×1) pass `version: "0.13.10"` instead of `"latest"`, so a uv release cannot silently change a build (this matters most in `release.yml`, which builds the published artifact). Dependabot's `github-actions` ecosystem bumps the *action ref*, never an action *input*, so this pin only moves when someone edits it — the monthly drift report flags it against the latest uv release (and flags any of the steps disagreeing with each other; it counts them itself), but flagging is all it does. Note pinning does **not** make setup-uv network-free: on a GitHub-hosted runner uv is not in the tool cache, so `getArtifact` still fetches `raw.githubusercontent.com/astral-sh/versions` for the download URL — a fetch that has been observed to fail transiently. Re-run the job when it does. (Bumped 0.11.33 → 0.12.17 on 2026-09-19. uv 0.12 is a **breaking** minor line — PEP 625 sdist formats and some wheel entry points are now rejected, *including when referenced by an existing lockfile* — so the pin was moved only after running every uv command CI runs against the real tree: `lock --check` (the lock is accepted unchanged), `sync --frozen`, the four gates, `run python -m build` + the py.typed wheel assertion, bandit and pip-audit. A green unit suite alone would not have covered the release path. Bumped again 0.12.17 → 0.13.9 on 2026-11-24, the same way: 0.13's breaking changes (default stable Python 3.15, `--require-hashes` in included constraints files, Windows ARM64, the distutils `.pth` patch) touch nothing here, because `.python-version` pins the interpreter and CI uses no constraints files. Every CI uv command was replayed under 0.13.9 in a scratch environment; the lock was accepted unchanged. Bumped again 0.13.9 → 0.13.10 on 2026-11-30 for **GHSA-vjvj-3m3f-fgmm** (low), published 2026-11-24, the day 0.13.9 was pinned: a stale pin can also be a VULNERABLE one, and pip-audit never sees the uv binary. The drift report now checks the pin against uv's published advisories. Every CI uv command was replayed under 0.13.10; the lock was accepted unchanged.)
- **The CI test matrix needs `UV_PYTHON`, or every leg runs 3.13:**
  - **What happens:** `uv sync` and `uv run` pick the interpreter from `.python-version` (3.13).
    A `uv python install 3.11` step only installs it; it does not select it.
  - **Until 2026-11-24** the "py3.11 / py3.12 / py3.13" jobs all ran CPython 3.13.15. Their logs
    said so (`Using CPython 3.13.15`) and nobody had looked.
  - **Now:** `ci.yml`'s test job sets `UV_PYTHON: ${{ matrix.python-version }}`, and an assert step
    fails the job on a mismatch. Do not remove either.
  - **The other `uv python install X` steps are still inert**
    (lint, pre-commit, security, release, live-smoke): those jobs run 3.13. That is harmless for
    mypy, which targets `python_version = "3.11"` from config.
  - **The L1 golden must be version-stable.** `_fmt_ann` maps `pathlib._local.` to `pathlib.`
    (3.13 moved `Path`). Type aliases are recorded on every version, because their `__module__`
    differs by version. `_pep604` rewrites `Optional[X]`/`Union[A, B]` (3.11-3.13) as
    `X | None`/`A | B`, which is how 3.14+ print them. A golden regenerated on one version must
    pass on every version in the matrix: 3.11-3.15 since 2026-11-30.
- **The workflows are hardened (2026-11-30); keep them that way.** zizmor (`uvx zizmor --offline .github/workflows/`) went from 62 findings to 1 informational.
  - **Pins:** every `uses:` is a commit SHA with a `# vX.Y.Z` comment. Dependabot moves the two
    together, and a tag can no longer be re-pointed under us.
  - **Credentials:** checkout runs with `persist-credentials: false`. No step pushes with git;
    `gh` gets `GH_TOKEN` explicitly.
  - **Permissions:** `ci.yml`, `pre-commit.yml` and `security.yml` state `contents: read`.
  - **`release.yml` is least privilege:**
    - the workflow token is read-only;
    - only `github-release` gets `contents: write`. ➡️ Since 2026-12-04 no job has
      `id-token: write`: the `publish-pypi` job was removed when PyPI publishing stopped;
    - the `ci` job, which runs the whole dev dependency tree, holds neither;
    - the release jobs restore no setup-uv cache (cache poisoning);
    - tag-derived values reach shell through `env:`, never `${{ }}` inside `run:`.
  - **Left on purpose:** zizmor's `superfluous-actions` note. `softprops/action-gh-release` is
    SHA-pinned rather than replaced by `gh release`, because a rewrite of the release step can
    only be tested by a real release.
  - **Also fixed (history; that job is gone since 2026-12-04):** `publish-pypi` listed only
    `needs: build`, so its environment URL read an undefined `needs.validate`; actionlint found it.
  - **Repository settings enforce part of this (2026-12-01):**
    - Actions require full-length SHA pins, so an unpinned `uses:` now **fails to start**
      instead of merely being flagged;
    - the `pypi` environment deployed only from `v*` tags (➡️ DELETED 2026-12-04, with the
      maintainer's approval: nothing publishes to PyPI any more);
    - **only admins can create, move or delete `v*` tags** (ruleset "Protect release tags",
      2026-12-04). Write collaborators could otherwise start a release, or re-point a tag that
      unlocked consumers follow;
    - **only admins and Dependabot can create, update or delete ANY branch** (ruleset "Branches:
      admin and Dependabot only", 2026-12-04; bypass = admin role + the Dependabot app, id 29110):
      - a repo owned by a personal account has no Read role (its collaborators always get write;
        the API ignores `permission` there), so this ruleset is what makes a collaborator
        read-only for code;
      - **if Dependabot PRs ever fail to push or rebase, check this bypass first**;
      - **it covers `main` too, so a merge needs `gh pr merge --admin`** (a plain merge answers "the
        base branch policy prohibits the merge"). That is deliberate: it also stops a collaborator
        merging his own PR from a fork. `--admin` passes only this ruleset; "Protect Main Branch"
        has NO bypass (`current_user_can_bypass=never`), so PR + required checks still apply. Wait
        for green before every merge;
      - write collaborators can still edit issues, labels, the wiki and GitHub Releases (text and
        assets). Consumers install by tag, not from Release assets;
    - CodeQL default setup (Python and Actions) runs on PRs, on pushes to main and weekly.
  - **Run both linters after any workflow edit.** For actionlint
    (`uvx --from actionlint-py actionlint`), the `thailand` runner label is a known custom-label
    note.
- **Ruff is UNFROZEN (since 2026-08-31, at 0.16.5; the live pin is `uv.lock` + `.pre-commit-config.yaml`, not this sentence) — Markdown is permanently excluded via `extend-exclude = ["*.md"]`:** ruff 0.16+ formats Python code blocks inside Markdown by default, which would collapse the intentionally column-aligned inline comments in ~40 doc files (`CLAUDE.md`, `README.md`, `AGENTS.md`, `docs/`) — the reason ruff was frozen at 0.13.2 from 2026-08-25 to 2026-08-31 (Dependabot bumps rejected 3×: #61 → #78 → #88). The freeze's deferred question was settled by the `extend-exclude = ["*.md"]` line under `[tool.ruff]`: it preserves pre-0.16 behavior byte-identically (0.13.2 never touched `.md`), so **do not remove it** when tidying config. A ruff bump is a **2-place change**: the dev-group lock (`uv lock -P ruff==X`) and the `rev:` in `.pre-commit-config.yaml` — keep them in lockstep. Note Dependabot STILL never proposes ruff bumps (the `@dependabot ignore` from PR #88 lives in Dependabot's server-side state and was deliberately left in place); the monthly dependency-drift workflow reports ruff staleness instead, and bumps are applied by hand. That report also checks the two places agree, because a half-applied 2-place change fails nothing on its own.
- **Classify asset types by `securityType` CODE, never by `securityTypeName`:** the API's own display name for code `Q` carries a typo ("Prefered Foreign Stocks"), and names are localizable. `AssetType.from_security_type()` maps codes case-insensitively and returns `UNKNOWN` for anything new (never raises). There is deliberately no `AssetType.BOND` — bonds appear nowhere in SET's stock APIs (no `/api/set/bond/list`, none in the stock list; live-probed 2026-08-03).
- **An unknown TFEX series is `SeriesNotFoundError` (0.27.0), not `SymbolNotFoundError` — key on the class hierarchy, not the name:** both per-series endpoints (trading-statistics, underlying-price) answer an unknown series with HTTP 404 (live 2026-11-03, `ZZZZ99`); `AsyncDataFetcher.fetch_json` raises the generic `HTTPStatusError` for every non-2xx, and `services/tfex/_series.fetch_series_json` converts **only the 404** into `SeriesNotFoundError(HTTPStatusError, NotFoundError)`. It must stay a STRICT SUBCLASS of `HTTPStatusError` — that is what makes it additive (every 0.26.x `except HTTPStatusError` still catches it). The series LIST endpoint takes no symbol and keeps the plain `HTTPStatusError` (a 404 there is a wrong route). ⚠️ settfex's `HTTPStatusError` shares its NAME with httpx's — a consumer's `except httpx.HTTPStatusError` never fired (a downstream 503-instead-of-404 bug); tell callers to import from `settfex.exceptions`.
- **The DR-profile endpoint 404s for perfectly valid non-DR symbols:** `/api/set/dr/{sym}/profile` answers ANY non-DR (even `CPALL`) with HTTP 404 `{"message":"Invalid DR"}` — so the service raises `SymbolNotFoundError` with `suggest=False`; letting the symbol suggester run would produce the absurd "'CPALL' not found — did you mean 'CPALL'?". A 404 here means "not a DR", not "unknown symbol".
- **`indicativePriceSymbol` is sometimes null while `indicativePriceUrl` is not:** several DRs (HERMES80, BYDCOM80, NDX01 in live probes) return `indicativePriceSymbol: null` but still carry the full expression URL-encoded in `indicativePriceUrl`'s `symbol` query param. `DrProfile.indicative_expression` recovers it from the URL automatically — don't treat a null symbol field as "no expression".
- **The DR "indicative price" service was REMOVED in 2.0.0, at the data owner's request — do not reintroduce it:** until 2.0.0 `dr_indicative_price.py` priced DRs from a third-party chart scanner (TradingView), and `Stock.get_latest_price()` used it for DRs BY DEFAULT. The operator's ruling (2026-12-02): DR data comes from SET only, and settfex must not access TradingView in any way. SET publishes **no** DR fair-value number (live-checked 2026-12-02: its DR page's "Indicative Price" menu just opens `indicativePriceUrl`, an external chart, in a new tab), so a DR's price is its own SET trade (`get_latest_price()`, `get_info()`). `prefer_dr_indicative` is accepted and ignored with a `DeprecationWarning` until 3.0.0, because callers were told on 2026-12-02 to pass it. `tests/services/set/stock/test_dr_price_from_set.py` fails if any file in the package names TradingView. `indicativePriceSymbol`/`indicativePriceUrl` stay on `DrProfile` as SET's verbatim data, never requested.
- **ThaiBMA was REMOVED in 1.0.0 — the site forbids automated access:** since about 2026-11-21 `www.thaibma.or.th` answers every automated request with a Cloudflare HTTP 403 page saying *"Automated access is not permitted … please use the ThaiBMA API service at https://apiportal.thaibma.or.th"*. 0.30.1 raised `BlockedError` for it; 1.0.0 removed `settfex.services.thaibma` (and `StaleDataError`, which only it raised). The operator decided (2026-11-23) not to apply for ThaiBMA's API, and the Bank of Thailand API replaced it. **Do not reintroduce a scraper of the ThaiBMA website**, and do not work around a data owner's prohibition with headers, cookies or browsers. The old service's design notes (roll-back, units, one-request-per-year history) are in git history and the CHANGELOG.
- **BOT tokens are PER PRODUCT — one token cannot call another product:** each portal credential is bound to one product plan. A Statistics token on an Interest Rates endpoint gets HTTP 403 `{"error": "Access to this API has been disallowed"}` → `BotAccessDeniedError` (names the env var). The License Check gateway answers a wrong PATH with `"Requested endpoint is forbidden"`, which is a different 403 (the token was accepted). The portal shows a *Token* and a *Token Hash*; the header takes the **Token**. `resolve_bot_token` order is argument → `BANK_OF_THAILAND_TOKEN_<PRODUCT>` → `BANK_OF_THAILAND_TOKEN` → the same in `.env`. **Tests never read a real `.env`:** `tests/conftest.py` sets a dummy `BANK_OF_THAILAND_TOKEN` (which resolves before any file is read) and clears the product variables. A test that needs "no token" must clear it and pass its own `env_file`.
- **The official BOT OpenAPI documents get SHAPES wrong — the code follows the API:** live 2026-11-23, against all 17 docs (`portal.api.bot.or.th/system/api_details/<id>/oasdocument/<name>.json`, loaded by the JS catalogue). Field NAMES matched; the shapes did not: `data_detail` / `report_remark` / `report_source_of_data` / `observations` are declared objects but are LISTS; the holiday doc declares a bare list but the API wraps it in `{"result": {"api", "timestamp", "data": [...]}}` (and names the old `X-IBM-Client-Id` scheme); daily average FX and License search/detail have NO response schema. So the models were built from saved responses (`tests/services/bot/fixtures_bot/`), not the docs' types.
- **BOT values are STRINGS and missing ones are `""`:** `"1.15000"`, `""` for BIBOR 9M. Models parse to `float | None` (`""`/`"-"` → None); text that is not a number stays text (`coupon_rate`: `'Discount'`, `'Compounded THOR  0.05'`). Periods stay BOT's text where the frequency varies (`2026-11-20`, `2026-10`, `2026-Q3`, `2025`), and are `date` on the daily-only endpoints.
- **Three BOT error shapes that are not 4xx JSON:** (1) a daily endpoint called WITHOUT its periods answers **HTTP 404** `{"Message": "No HTTP resource was found that matches the request URI …"}`, so settfex always sends both periods (default: the last 7 days in Asia/Bangkok, 30 for auctions); (2) Debt Securities Auction without periods answers **HTTP 200** with `success: "false"` and an error list → `BotApiError`; (3) an unknown Statistics series code answers **HTTP 200** with every field `null` and `observations: []` → `BotSeriesNotFoundError` (otherwise it reads as "no data in the window").
- **BOT's gateway answers a TRANSIENT back-end failure with HTTP 400 "technical error", which is retried (2026-12-09):**
  - The body is `{"httpCode":"400","httpMessage":"Bad Request","moreInformation":[{"message":"technical error"}]}`.
  - Each failure took ~15 s. The same Statistics `/observations` request (THOR 6M average from
    2026-11-25) went 400, 400, then 200 within a minute, and the controls passed, so it is not
    the request's shape.
  - `BotClient.get` retries ONLY that exact body (`_is_gateway_technical_error`), up to
    `config.max_retries` times with a doubling `retry_delay`. A persistent one raises the
    unchanged `HTTPStatusError` (400).
  - Do not widen the match to "any 400": every other 400 is a real client error and must fail
    fast.
- **Four BOT Interest Rates tables have been EMPTY since 2024-12-27 and still answer 200:** external interest rates, the spot rate, swap points (each with BOT's remark *"This table has been discontinued"* → `header.is_discontinued`) and THB implied rates (NO such remark, same empty rows). `BotReport.has_values` is the reliable check: placeholder rows still arrive, so `len(report) > 0` is not data. No `get_*` convenience function exists for these four; the service methods remain.
- **BOT government yields are MONTHLY, and the series search lists DEAD codes first:** "T-Bill & Government Bond Yield" at 1M..20Y exist only as monthly averages (`FMRTINTM00284`.. `00306`, 2024-07 → latest month, published the 10th of the next month). The search returns the discontinued `FMRTINTM00027`-`49` (ended 2025-07) FIRST. Daily short rates: THOR (`FMRTTHORD00003`) and THOR averages 1M/3M/6M (`FMRTTHORAVG{1,3,6}MD0000{4,5,6}`), same-day; BIBOR (Interest Rates). The verified codes are `KNOWN_SERIES`; re-verify `observation_end` before trusting any code, because codes get replaced.
- **Settrade is a SEPARATE Incapsula cookie domain — and the `Referer` is mandatory:** `www.settrade.com` (the analyst-consensus service) is SET Group's retail portal but a different host from `www.set.or.th`, with its own cookie jar. Proved by a 2×3 warm-URL/referer matrix (live-probed 2026-08-16): a session warmed on `www.set.or.th` → **403**; a warmed settrade session with **no** `Referer` → **403**; a warmed settrade session **plus** any `www.settrade.com` referer → 200. The warm URL need not be symbol-specific and one warmed session serves every symbol, so `SessionManager` gained a third `warmup_site="settrade"` (warms `https://www.settrade.com/th/home`) and `get_session_for_url()` routes by host. **Never let a settrade URL fall through to the SET warmup** — it would 403 every request.
- **SET can answer the warm-up with a CHALLENGE under HTTP 200, and that is not a warm-up (2.1.0):**
  - **Observed 2026-12-31** on `www.set.or.th`, at 18:40 and 19:41 ICT: the API answered 403 with an
    ~880-byte page both times. At 19:41 the homepage was recorded too: HTTP 200 with a 212-byte
    page. Both pages load `/_Incapsula_Resource`. It is intermittent: other sessions from the same
    machine worked in the same hour.
  - **What an overnight test showed (2027-01-01, 00:48-07:59 ICT, one round every ~30 minutes):** the
    challenge meets NEW sessions, on and off. 3 of 13 new SET sessions were accepted, and one session
    kept from 03:53 was accepted 8 times out of 8, up to 4 h 04 min old, within minutes of new ones
    being refused. New TFEX sessions: 0 of 5, on a gate of its own. A plain browser on the same
    connection passed, because it runs the page's script. No sign that settfex's speed causes it.
    What switches it on and off is unknown.
  - **Two challenge pages, not one:** the 212-byte script page, and an 845-953-byte page whose
    `edet=12` is Imperva's code for a CAPTCHA.
  - **What was wrong until 2.1.0:** `status_code == 200` counted as success, so the challenged
    session was cached for an hour and each refused call cost 4 requests.
  - **The rule:** `looks_like_incapsula_page` = the marker **and** a small HTML body. The marker
    alone proves nothing, because Incapsula can inject the same script into a genuine page.
  - **`BlockedStatusError` is a `BlockedError` AND an `HTTPStatusError`** because `fetch_json` raised
    the latter for the same answer. Only 403/452 are checked: any other status keeps its meaning.
  - **Two things kept on purpose.** The request still goes out once after a challenged warm-up
    (the holiday endpoint answers without cookies). A 403 on a session whose warm-up was fine still
    re-warms once, because an expired cookie draws the same page.
  - **Never solve it, and never pick a curl_cffi version or a browser target as a way past it.**
  - The test pages are SYNTHETIC beyond the first 260 characters of the 403 page. A real capture
    carries the caller's public IP (`cip=`) and incident ids: screen it before committing one.
- **An accepted session is KEPT until the site refuses it, and requests take turns (2.2.0). Do not
  "tidy" these back:**
  - **No age limit by default** (`cache_ttl=None`; 3600 until 2.1.0). Renewing a working session
    hourly swapped it for a new one the site may challenge (the overnight test above). An accepted
    warm-up is the only thing kept: a failed one (HTTP 503, no connection) is still retried.
  - **The cache key changed on purpose** (`<site>_kept_session_<browser>`). Versions ≤ 2.1.0 delete a
    row older than an hour, and ≤ 2.0.1 may store a challenged session, so a shared key would let an
    older install on the same machine destroy a kept session.
  - **`_generation` is what makes one refusal cost one homepage visit.** A 403/452 is now the only
    thing that renews a session, so a batch is normally refused together; on 2.1.0 six workers made
    six visits, each discarding the session the last one had opened.
  - **`_pacing.turn` and `wait_for_slot` are two things for a reason.** With slots alone, the
    homepage visit queues BEHIND the batch and every request in front of it leaves with the refused
    session. `turn` keeps one request at the front; a warm-up or a retry skips it.
  - **`LoopLock`, not `asyncio.Lock`,** for any lock that outlives an event loop: a plain one that was
    waited on in one `asyncio.run()` raises `RuntimeError` in the next (a 2.1.0 bug).
  - **SEC, BOT, the earnings-call API and YouTube are not paced.** `weblink.set.or.th` is (it is under
    `set.or.th`). Unit tests switch pacing off in `tests/conftest.py`; `test_pacing.py` turns it on.
  - **Unknown:** how long past 4 hours a session lasts, and what happens when SET's own `charlot`
    cookie (24 h) expires. The design does not depend on either: a refusal renews the session.
- **`SessionManager.reset_instance()` matches on `"<site>_"`, not the bare site name:** instance keys are `f"{warmup_site}_{browser}"`, so the old bare `startswith(warmup_site)` made `reset_instance("set")` also match `settrade_chrome120` and silently close the Settrade session. Harmless until `settrade` landed (no two earlier site names were prefixes of one another); a test now pins it. Any future site name that extends an existing one has the same hazard.
- **The analyst-consensus endpoint answers an uncovered symbol with HTTP 500, not 404:** `/api/set-fund/consensus/stock/{sym}/consensus` returns 500 for anything it has no consensus record for — **including valid SET common stocks** (`ABICO`), DRs (`GOOG80`) and warrants (`JAS-W4`). For a **listed** symbol it is therefore raised as a plain `FetchError(status_code=500)`, never `SymbolNotFoundError`: the suggester would emit the absurd "'ABICO' not found — did you mean 'ABICO'?" (the mirror of the DR-profile 404 gotcha above). A genuine server error is indistinguishable, so retry once before concluding a symbol is uncovered. ⚠️ **But a typo gets the same 500, and since 0.25.0 it is told apart:** on a 500, `_is_listed_symbol()` (`list.py`) consults the SET stock list — the in-process one if `get_stock_list()` already ran, otherwise **one** load per event loop (`include_indices=False`, `max_retries=0`; a failure is remembered and answers "unknowable") — and a symbol that is not listed raises `SymbolNotFoundError(status_code=500)` with a real `.suggestion`. Only the per-symbol table is classified; the whole-market summary (which passes `symbol="SET"`) never is. `tests/conftest.py` stubs the lookup to "unknowable" for every unit test, because a test that patches only the consensus fetcher would otherwise send a live SET request.
- **A listed stock nobody covers returns ZEROS, not nulls:** `TCC`/`MORE`/`PROUD` answer HTTP 200 with `consensuses: []` **and every aggregate row filled with `0.0`** — a 0.0 target price is indistinguishable from a real one. The zeros are kept verbatim (repo convention: record the anomaly, never rewrite the payload); `AnalystConsensus.has_coverage` is the guard, and it is a **computed field** so it survives `model_dump()` into Parquet. The service also logs a warning.
- **An analyst-consensus AGGREGATE row is not any one broker's row:** every column in `average`/`median`/`high`/`low` is aggregated independently. On GULF (2026-08-16) `high.target_price` was `91.0` from one broker while `high.target_price_change` was `12.0` from a *different* broker whose target was `79.0` — so never reconstruct one field from another across an aggregate row. Worse, the change columns only aggregate the brokers who actually revised (2 of 16), so `average.target_price_change` is **not** `average.target_price` minus a previous average.
- **The analyst-consensus table endpoint has NO language dimension:** `?lang=` is silently ignored and the `th`/`en` payloads are byte-identical (`recommend` is broker-supplied English free text like `"Buy"` / `"Outperform Market"`). `fetch_analyst_consensus()` deliberately takes **no** `lang` argument — do not add one "for consistency". Only the *overall* summary endpoint honours `lang`. That summary answers an unknown symbol with HTTP 200 and `overall: []`, exactly like a listed symbol with no coverage. **Since 0.26.0 it raises `SymbolNotFoundError`** (`status_code=200`, with a `suggestion`) when the stock list says the symbol is not listed — 0.25.0 warned (registry id `consensus-overall-unknown-symbol`, now retired) and returned the empty summary. `fetch_overall_raw()` never warns.
- **Analyst-consensus units come from the rendered column headers, not a guess:** `currentYearNetProfit` is in **million baht** (`กำไรสุทธิ (ล้านบาท)`) and `currentYearDiv`/`nextYearDiv` are a dividend **yield in percent** (`DIV (%)`), not baht per share — both confirmed against `tableAnalystConcensus` on 2026-08-16. Every numeric field is nullable on real broker rows (`targetPriceChange`, `nextYearPe`, `currentYearPbv`, `nextYearDiv` all observed null on CPALL), and `lastResearchURL` is null for many covering brokers (only 9 of GULF's 16 published a PDF).
- **pandas 3 changed what `to_dataframe()` returns for missing values — and the library supports BOTH majors (`pandas>=2.0.0`), so the same call differs by install:** on pandas 3 a string column is typed `str` and a missing value is **`NaN`**; on pandas 2 it was `object` and **`None`**. `value is None` therefore silently stops matching — **`pd.isna(value)` is the only portable check** (two tests were pinned on `is None` and went red on the 3.0.5 bump; they now use `pd.isna`). Two further differences found by differencing the two majors on the same fixture: tz-aware datetime columns move `datetime64[ns, +07:00]` → `datetime64[us, +07:00]` (**no test caught this** — resolution, not values), and `NaN` is **invalid strict JSON**, so `json.dumps(df.to_dict("records"))` now emits a bare `NaN` token that Python's tolerant loader accepts but `JSON.parse` and other strict parsers reject — use `df.to_json()`, which correctly writes `null`. **`df.attrs` survives** copy, column selection and `head()` on pandas 3, so the year metadata on the analyst-consensus frames is safe. pyarrow is **not** required by pandas 3 — the `str` dtype falls back to a numpy object store.
- **The stock LIST has no trading-sign field — `remark` is empty on every row:** live-probed 2026-09-19, all **3,954** rows of `/api/set/stock/list` return `remark: ""` and the payload has **no `sign` key at all**. `StockSymbol.remark` looks like the natural place for SP/NC/NP and never carries it; the list is a static directory (name/market/industry/sector/securityType), not trading state. The sign lives on `/api/set/stock/{sym}/info` (per symbol, every security type) and on index-composition rows (`IndexConstituent.sign`, common stocks only). Note the list payload also carries an `oldSymbols` key that `StockSymbol` does not model — reachable via `fetch_stock_list_raw()`.
- **SET's `sign` packs MULTIPLE codes into ONE comma-separated string — `sign == "SP"` is a bug:** real values include `"SP, NC"`, `"SP, CB, CS"` and `"SP, CB, CS, CC"`; only 1 of the 28 suspended stocks on 2026-09-19 had a bare `"SP"`. Use `StockInfo.signs` / `has_sign()` / `is_suspended`, or the module-level `parse_signs()` on a raw composition row. `parse_signs` also uppercases and drops empty segments, so `"sp, , nc"` → `['SP', 'NC']`.
- **`market_status` is NOT a suspension flag:** it reads `'Closed'` for every symbol outside trading hours, so a suspended symbol looks identical to a normal one after 16:30. `StockInfo.is_suspended` deliberately reads the per-symbol **sign**, never `market_status` (a test pins both directions). A halted symbol also answers HTTP 200 with `last`/OHLC/volume all `null` and an empty book — data, not an error; use `prior` for its last known price.
- **SET's INDUSTRY-level index compositions return ZERO constituents — mai's `-m` ones do not:** live-probed 2026-09-19, `AGRO`, `CONSUMP`, `FINCIAL`, `INDUS`, `PROPCON`, `RESOURC`, `SERVICE` and `TECH` all return `stockInfos: []` (HTTP 200, no error), while `AGRO-m`…`TECH-m` return their real members. A market-wide scan must therefore use **SECTOR** for SET + **`-m` INDUSTRY** for mai — 36 requests covering 929 symbols, which is exactly the 929 `securityType == 'S'` common stocks in the stock list. (`MINE` is a genuinely empty sector; do not treat an empty composition as a failure.)
- **The composition route reaches COMMON STOCKS ONLY — count companies, not securities:** on 2026-09-18 SET's own Sign Posting page reported SP on 18 SET + 10 mai **companies** (28) and 40 + 13 **securities** (53). The sector scan returns exactly those 28; the other 25 are the warrant, `-F` and `-P`/`-Q` lines of the same issuers, reachable only one-by-one via `get_stock_info()`. A "suspended symbols" list built from compositions is therefore complete for stocks and silently missing every warrant/DW/DR.
- **The stock-info endpoint has NO language dimension, and its timestamp is nanosecond-precision:** `?lang=en` and `?lang=th` return byte-identical payloads (both `nameEN` and `nameTH` always present), so `fetch_stock_info()` deliberately takes **no** `lang` argument — do not add one "for consistency" (same shape as the analyst-consensus table endpoint). Separately, `marketDateTime` carries **9 fractional digits** (`...783886192+07:00`) — unique among the SET endpoints here; pydantic and `datetime.fromisoformat` both truncate to microseconds on 3.11+, and a test pins that it is truncated rather than rejected.
- **Over plain HTTP the quote block serves the BEST bid/offer level only:** `bids`/`offers` come back with one entry each, not the 5-level ladder shown on the set.or.th page (that depth is websocket-fed). Ladder `price` arrives as a **string** (`"44.75"`) and is coerced by the shared `BidOffer` model, which `stock/info.py` imports from `index/composition.py` rather than duplicating.
- **A stock-info 404 means "unknown symbol" — unlike the DR-profile 404:** `/api/set/stock/{sym}/info` answers an unknown ticker with HTTP 404 `{"message": "Invalid Stock Name"}` and resolves every real one, so `SymbolNotFoundError` is raised **with** the "did you mean?" suggester enabled (the opposite of `/api/set/dr/{sym}/profile`, which 404s for valid non-DRs and must pass `suggest=False`).
- **The session cache no longer unpickles (0.26.1) — and the `0700` rule stays, for a different reason:** until 0.26.1 the store was `diskcache`, which reads values back with **pickle** (CVE-2025-69872 / PYSEC-2026-2447, **no fixed release**, upstream dormant since 2023), so write access to `~/.settfex/cache` was code execution in the caller's process, and every consumer's pip-audit flagged it on a *runtime* dependency. `settfex/utils/session_cache.py` is now stdlib **`sqlite3` holding JSON text** (`sessions.sqlite3`, WAL, created `0600`): `json.loads` on read, a row that is not a JSON object is a miss, and the old `cache.db` is **never opened** (one extra warm-up after upgrading; an INFO line says it can be deleted). The public API is unchanged. **Do not reintroduce a pickling store.** The directory rule is unchanged because the cookies are credentials: `_secure_cache_dir()` creates it `0700` and **chmods an existing default one in place** (logged at INFO); a directory the caller passed is created `0700` when new but, if it already exists group/other-writable, is **reported and left alone** — a shared cache can be deliberate. Windows is skipped (POSIX bits do not express this), and every permission step is inside `try/except OSError`. Tests pin the permissions, the no-unpickle property and the store's behaviour in `tests/utils/test_session_cache.py`.
- **Cached cookies are restored WITH their domain (0.26.3) — never restore one without it:** curl_cffi binds a domain-less cookie to the host of the FIRST request that carries it (`Cookies.get_cookies_for_curl` fills an empty domain from the current request), so until 0.26.3 — when the cache kept name → value only — the first request after a restore decided where a site's Incapsula cookies went, foreign host included (a loopback test proved it). The cache row now carries `cookie_jar` (domain, host-only flag, path, secure, expiry) and `_cookie_from_cache` rebuilds an exact `http.cookiejar.Cookie`; a row without it (≤ 0.26.2), with a malformed cookie, or with a domain outside the site's own is a **miss**, never a guess. The plain `cookies` map is still written for 0.26.1/0.26.2 readers. Live shape (2026-11-02): `.set.or.th` / `.tfex.co.th` / `.settrade.com` for `visid_incap_*`/`incap_ses_*`, host-only `www.<site>` for `charlot`. ⚠️ **Test trap:** with plain `localhost` vs `127.0.0.1` as the two hosts a domain-less cookie reaches NEITHER — use dotted names via `CURLOPT_RESOLVE`. `get_session_for_url()` likewise matches the **hostname** (equal or subdomain), not a substring of the URL.
- **SEC's iDisc listing sits behind Akamai Bot Manager since 2026-11-10/11 — `BotChallengeError` (0.28.0), and cookie warming does NOT help:** that night SEC's infrastructure changed (a downstream archive's response headers: the listing's F5 `TS01…` cookies became Akamai's `ak_bmsc`, and HTTP/3 `alt-svc`, HSTS and a CSP appeared). Since then the listing GET **sometimes** answers a client that runs no JavaScript with an HTTP 200 interstitial (`bm-verify` + `/_sec/verify` proof-of-work POST, SEC-branded loader iframe `/interestial-challenge`). **Not maintenance:** the operator's browser on the same IP saw the normal listing on 11-17 and 11-19, while SEC's real maintenance answers came from `capital.sec.or.th` (`maintenance.sec.or.th` on 11-10 from 22:24, an Azure fallback all night 11-18). **Intermittent:** on 11-19 a settfex listing passed at 09:05, and three bare GETs were challenged at 09:10-09:11. **Tested and ruled out: keeping the `ak_bmsc` cookie** (one session, two GETs, 6 s apart, both challenged). Akamai waits for the script's proof of work. That is why the SET approach (Incapsula issues a valid cookie on a plain visit) cannot carry over. ⚠️ **Do not make settfex solve the challenge** (run the JS, send the token, drive a headless browser). That circumvents a bot-detection control; the library recognises it and stops. A headless Chromium with a fresh profile drew a 403 "Block Response" page (Akamai reference-format Support ID) at 08:40 on 11-19. **Downloads, once (11-19 21:44):** a downstream archive's known-good `Download?FILEID=dat/news/…` answered SEC's 118-byte "file not found" page **with an `ak_bmsc` cookie** (download answers had set F5's `TS01…` only). The file existed: `weblink.set.or.th` at the same path served identical bytes at 22:07, so that `SoftNotFoundError` was false. Another file downloaded normally at 22:03. Cause not established. ⚠️ **`ak_bmsc` alone proves nothing:** SEC's GENUINE not-found page carried it too (2026-11-20 06:25, a `dat/annual/` path SET also 404s).
- **SET's financial-statement `download_url` is the SAME FILE as SEC's `Download?FILEID=` — and settfex downloads from SEC on purpose:** `weblink.set.or.th/dat/news/<YYYYMM>/<name>.zip` and `market.sec.or.th/public/idisc/Download?FILEID=dat/news/<YYYYMM>/<name>.zip` returned identical bytes (CPALL Q3/2569 Thai, sha256 `d61e0115…`, 665,602 B, 2026-11-19). It is also the link behind the "งบการเงินล่าสุด" (latest financial statements) button on SET's quote page, rendered server-side. One zip per language (`…T`/`…E`, different files). Why SEC stays the document source: SET's factsheet lists **five periods** (SEC: years), statements only (SEC: five categories), and no completeness accounting. Why SET's link still matters: neither it nor `weblink` is behind the Akamai challenge, so it is the fallback for the latest statements. It is **not earlier**: CPALL's file is stamped 13:28, SET's news item linking it came at 17:00, and `weblink`'s `Last-Modified` is 01:00 the next day. A downstream consumer measured the factsheet at a median of about 12-36 h after the SEC stamp (99/99 later). ➡️ **Since 0.29.0 the SEC download service falls back to this host itself** (operator decision 2026-11-20; see the SET-fallback gotcha below), so the "no SET downloader" rule this sentence used to state is superseded. The quarter code `9M` ("ไตรมาส 3", quarter 3) exists alongside `6M`/`Q9`.
- **SEC downloads fall back to SET's copy (0.29.0) — the design rules:** on the operator's decision (2026-11-20, "ให้ทำ ผู้ใช้งานจะได้ใช้งานได้ต่อเนื่อง" — do it, so users can keep working), `DocumentDownloadService(set_fallback=True)` (the default) answers any SEC `FetchError` for a `Download?FILEID=<path>` file by fetching `weblink.set.or.th/<path>` ONCE (`_set_weblink_url`, `_download_set_copy` in `download.py`). Rules that keep it honest: (1) **only verified prefixes** (`SET_WEBLINK_FILEID_PREFIXES` = `dat/news/`, `dat/f56/`; byte-identical in every live comparison) — `dat/annual/` stays out until a sample proves SET carries it; never map IPOS/fsdl/viewdoc/capital; (2) **SET's answer goes through `_raise_for_non_document`**, so a page from SET is never a file; (3) **never silent**: `DownloadedFile.source == "set_weblink"`, `file_url` = the SET URL, `requested_url` = the SEC URL, `fallback_reason` = SEC's error, plus WARNING logs; (4) **both fail → SEC's error is raised** with a PEP 678 note carrying SET's answer (`raise reason from None`); (5) **in a batch, a block stops each host separately**: after SEC's first `BlockedError` nothing more goes to SEC (eligible files then come from SET; `_download` returns SEC's error alongside a successful fallback so the batch can see it), and after SET's first `BlockedError` nothing more goes to SET (`_SetFallbackState`). `set_fallback=False` is exactly 0.28. ⚠️ This shipped **without a deprecation period** although it changes what a failing download does — no `except` stops catching anything and the bytes are identical, but a caller that must have SEC-served bytes has to opt out; the CHANGELOG 0.29.0 **Changed** entry says so. Page errors also carry **`set_cookie_names`** (names only, never values; `headers` still drops `Set-Cookie`) — parsed by `set_cookie_names()` from curl_cffi's comma-joined header, where an `Expires=Thu, 20 Nov` date also contains `, `.
- **A downloaded file's NAME is untrusted input — never join it to a directory unsanitised (1.0.1, GHSA-5746-7xx4-rrhq):**
  - **What went wrong:** until 1.0.1, `DownloadedFile.save(dest_dir)` used the server's
    `Content-Disposition` filename (URL-decoded) verbatim. `../`, `..%2F`, IDISC's bare-header
    form and an ABSOLUTE path all wrote outside `dest_dir`; `Path(dest) / "/abs"` discards
    `dest`. `download()` accepts any absolute URL, so whoever answers a URL chose the file
    written.
  - **The rule:** every name from a server or a URL goes through `_safe_filename` (one path
    component; control characters and `:` replaced; `""`, `.` and `..` fall back), and `save()`
    re-applies it.
  - **Restricting download hosts and capping body size were considered and declined**
    (operator, 2026-11-30). `download()` still fetches any URL, so the filename rule is the
    guard: keep it.
  - **Same release, a data-loss bug:** `save()` reads a path that does not exist yet as a FILE.
    A batch's `dest_dir` is therefore created as a directory first (`_finish`). Without that, a
    batch into a new directory kept only its last file while `is_complete` said `True`.
- **SEC serves FOUR download-URL shapes; two of them were silently dropping live filings:** `classify_download_href` knew `Download?FILEID=<path>` and `ipos/Common/IPOSGetFile.aspx?id=`. **Key Financial Ratio** rows use two more, and both fell through to "not a download link" and made the row vanish — live-probed 2026-09-20 on CPALL, both real downloads: (1) recent rows (2026 Q1/Q2) link through `/public/idisc/Views/FinancialStatementDownload?query=<opaque base64>`, answering `application/zip` — a **134 KB zip of the real PDFs**; (2) older rows (2018, 2019) link through `/public/idisc/views/viewdoc?…&TransId=<id>&FileSeq=<n>`, answering `application/.tif` — a **36 KB scan of the original**. Mapped now as `file_id="fsdl:<blob>"` / `"viewdoc:<id>-<n>"`, both `file_kind=None` (neither URL states a type; `Content-Disposition` names the file at download time). After the fix, CPALL 2015-2026 returns **177 documents with `completeness()` exact in all five categories** — `key_financial_ratio` was `(13, 15)`. ⚠️ **Three things this should teach the next reader.** (a) **It falsifies the reporting issue's own finding:** its corpus scan of 39 captured pages found *zero* natural instances of a dropped row and stated P1 "has not been observed in the wild"; the first two live runs of the new accounting found four. A captured corpus can only show what was captured. (b) **The window is load-bearing:** a narrow recent window passed clean while the 2018/2019 rows were being dropped — **old filings use old URL shapes**, so a probe that only checks recent data cannot see them. (c) **Do NOT generalise the allowlist** into "any link under /public/idisc/ with a query is a download": the "display all results" ViewMore link has exactly that shape, and would become a phantom filing in every truncated section. Expect the list to grow; `ListingAccounting.no_link` is the mechanism that makes the next one visible, and a test pins the ViewMore link as not-a-download. Note `_fallback_filename` keys on the **colon**, not on an `ipos:` prefix: a real FILEID path never contains one, so every synthetic id is safely excluded from being sliced like a path.
- **The SEC LISTING path checks its HTTP status now — and a ViewMore failure DEGRADES rather than raising (issue #131):** `_run_search` used to return `post_resp.text` without ever reading `status_code`, so an error page parsed to zero rows and came back as `[]` with `has_losses == False` — indistinguishable from an issuer that filed nothing, and intermittent, so a backfill recorded the window as covered. Evidenced by a real **HTTP 505** from the listing host (2026-09-20). Two rules: non-2xx → `FetchError`; a 2xx body with **no result table and no section heading** → `ParseError`. The content rule is deliberately the weakest one that separates the populations, because the case it must never trip is a **genuinely empty listing** — a test pins it against every page this repo holds. It does **not** key on `ctl00_CPH_pnlControl`: the real ViewMore capture has that id and the trimmed `FS_VIEWMORE_HTML` constant does not, so a panel-id rule would call a legitimate page an error. ⚠️ **The severity ladder differs by leg, on purpose.** The POST leg raises (a total loss — nothing to fall back on). A **ViewMore** page is different: it *replaces* its section's inline rows, so 0.22.0's unconditional replacement meant a failing page **deleted the whole section, inline rows included, in silence**. A broken ViewMore is a *partial* loss, so it now keeps the inline rows, warns, and lets `completeness()` show the shortfall. `_map_rows` additionally refuses a **zero-row** input: within this package that can only be a non-listing body, since every captured page carries at least the placeholder row an empty section serves. ⚠️ **U-7 (0.25.0): a ViewMore page must never REDUCE the row set — and until 0.25.0 a *successful* one could.** Two ways, both silent: (1) a page that mapped to fewer documents than the inline rows replaced them anyway (no comparison), so a short or placeholder-only page deleted rows with `has_losses` still `False`; (2) a page whose `_map_rows` raised (`ParseError`/`IncompleteListingError`) escaped the loop, and the per-code gather then failed the **whole report code**, taking every sibling category's inline rows with it. Both now degrade exactly like an unusable page (`DegradedSection`, inline rows kept). The rule is a **count** (ViewMore docs for the category ≥ inline docs), **not identity** — a superset check by file id would flip the synthetic test pairs and misfire on `fsdl:` ids, which may be minted per request. On the degrade path `reported.update`/`supersede` are skipped, so `is_balanced` holds and the inline page's reported count stays for `completeness()`; on the replace path only the replaced category's reported count moves.
- **The live Thai `fs-kf` ViewMore page has been answering HTTP 500 since at least 2026-09-20 — an UPSTREAM bug, and it is why the degrade path exists:** probed 3× each, `th/fs-kf` returned 500 every time while `th/fs-norm`, `th/fs-mda` and all three `en/*` returned 200. On 0.22.0 this silently removed CPALL's entire Thai Key Financial Ratio section; now the listing returns 177 documents with `key_financial_ratio: (10, 15)` stated in `completeness()` plus two WARNINGs. **If you see a Thai KFR shortfall, check whether SEC has fixed their page before looking in settfex.**
- **~~`fs-r561` is an UNMAPPED ViewMore slug~~ — CLOSED in 0.22.2, and `fs-r562` with it:** `_CATEGORY_FOR_VIEWMORE_SLUG` used to map only `fs-norm`/`fs-kf`/`fs-mda`, the three sections one `FS` search returns, so a **56-1 or 56-2** section over the site's ~10-row inline cap truncated **even with `follow_view_more=True`**. 0.22.0's notes predicted it and said the shortfall WARNING would surface it — it did, reported by a downstream consumer reading `completeness()`. Both slugs were **live-probed, never guessed** (2026-09-20, CPALL/PTT/SCB × th/en), and the scale was larger than first reported: over a 2000-2026 window CPALL th 56-1 served **11 of 23**, PTT th 56-1 **11 of 25**, PTT 56-2 **10 of 15 in BOTH languages** — so it was never a Thai-only gap. Now 23/23, 25/25, 15/15, 15/15. ⚠️ **The `fs-` prefix is the site's own and is NOT a category hint** — `fs-r561` is served by the *56-1* search, not the FS one; a mapping keyed on the prefix would be wrong. Two surfaces state this fact: `_CATEGORY_FOR_VIEWMORE_SLUG` (used) and the public `SEC_VIEWMORE_SLUGS` in `constants.py` (**used nowhere**, so nothing would notice it going stale) — a test pins them equal.
- **SEC's old-format filings are on a FIFTH host and behind a JavaScript indirection (issue #133):** `capital.sec.or.th/…/get_zip_all_public_page.php` carries pre-2014 `.DOC`/`.XLS` filings. The URL answers **HTTP 200 with a 2 KB HTML page whose entire body is `document.location = '/tmp/<id>.zip'`** — so recognising the link is necessary but not sufficient, and `download()` resolves the redirect at download time (one extra request). Three properties the code depends on: the target is **minted per request** (`XP`/`sD`/`V1` for the same filing across three captures), so `file_url` stays the stable indirection URL and the `/tmp/…` one is never stored; it is **per-language** (the Thai request mints a different archive, so `lang` is part of the `capfin:<comp_id>-<year>-<period>-<lang>` id); and `comp_id` is a **different id space from `set_id`** in the same query — they are not interchangeable. The redirect pattern accepts an absolute URL on purpose, so the same-host check is live rather than dead code. ⚠️ **The `/tmp/<id>.zip` fetch itself must not leave the host either (0.28.0):** for some filings BigIP answers it with an HTTP/1.0 302 to an Azure fallback host serving SEC's maintenance page, which libcurl followed (as `GET / HTTP/1.0`, so Azure answered 505) and the error then named capital's host (a downstream archive's raw-byte capture, 2026-10-09). `_fetch_on_host` now fetches with `follow_redirects=False`, follows on-host redirects only, and raises `OffHostRedirectError` before any request leaves the host.
- **These old-format zips are MEMBER-STABLE, not byte-stable — do not key an archive on the container hash:** re-minting the same filing produced a different container sha256 while every member payload stayed byte-identical. Exactly **12 bytes of 334,498** differ, in four 3-byte runs, one per member: the Info-ZIP extended-timestamp (`UT`) extra field, i.e. the pack time. **Judge integrity per member.** A consumer that hashes the container will see a legitimate re-fetch as a new — or corrupted — object. (Also observed: one sample's embedded pack time *predated* the request that minted it, suggesting the server sometimes hands back a previously generated archive. INFERRED from two samples.)
- **~~`DownloadResult` loses `.failed` the moment you derive a new list~~ — CLOSED in 0.24.0 (issue #134), and the fix has one silent cost:** `.failed`/`.requested`/`.is_complete` were instance attributes on a `list` subclass, so slicing, `sorted()`, `list()`, concatenation and comprehensions all returned a plain `list` without them — 6 of 7 ordinary operations. Both containers are **Pydantic models** now, so the report is a *field*: it survives `model_dump()`, JSON and every boundary an agent or a pipeline crosses, which is the real reason a model was chosen (function-calling results are JSON, so an unserialized signal does not exist at the tool boundary). `is_complete` is a **computed field** for the same reason. ⚠️ **`isinstance(x, list)` is now `False`, and that is the one break that fails *silently*** — it takes the other branch rather than raising. Everything else is kept: `len()`, `bool()`, iteration, integer indexing, `in`, and **slicing, which returns a model**. `sorted()`/`list()` still yield plain lists because iteration is kept — sort `docs.documents` / `files.files`. `dict(model)` now raises; use `model_dump()`.
- **One failing report code no longer discards the others — and `has_losses` is now the only reliable "was it complete?" check:** `fetch_documents` collapses the requested categories to up to three `ddlReportType` codes run concurrently; the gather had no `return_exceptions=True`, so the first exception propagated before the collecting line ran and a total loss in `R562` threw away the `FS` documents that had parsed fine (issue #132). Now: **partial loss reports, total loss raises** — one code failing keeps its siblings' documents and records a `CodeFailure` on `accounting.failed_codes`; every code failing re-raises the first cause with its type and traceback intact. ⚠️ **Anything that is not a `FetchError` propagates untouched** — a settfex bug must not be laundered into an accounting row, where it would be buried in a field most callers never read. ⚠️ **Deliberately NOT an `ExceptionGroup`** despite the 3.11+ floor: `except FetchError` does not catch one, so it would silently break every existing handler. When every code fails, the other causes ride along as **PEP 678 notes** (`exc.add_note`) on the raised one — otherwise re-raising a single exception would quietly drop them, breaking the rule that a caller can always tell which code failed and why. **"First" means first in report-code order, not first to fail in time** (`gather` returns positionally), so the raised cause is deterministic across runs; a test pins that by making the last code fail instantly while the first yields 20 times. ⚠️ **Upgrade trap:** a `try/except FetchError` that treated "no exception" as "complete" now sees a partial result as a whole one — check `has_losses` / `failed_codes`. The same `return_exceptions` treatment was applied to the ViewMore gather, so a transport error there costs one section's completeness rather than the call.
- **`unlinked_hrefs` is sampled for DIVERSITY, not "the first 20" — and that is the whole point:** `RowTally.unlinked_hrefs` keeps a capped sample of the hrefs behind `no_link`, because every unknown download shape so far (`fsdl`, `viewdoc`, `capfin`) was found by a human looking at a dropped row's URL, and each time that meant re-parsing the page by hand. The sampler takes **one href per distinct `(host, path)` first**, then fills to the cap of 20 — so thirty instances of an already-known shape can never crowd out the single instance of a new one, which is exactly the row worth seeing. `no_link` stays the true total, and `plus()` **re-samples** on merge rather than concatenating, or a merge could exceed the cap or lose the property the sample exists for.
- **`IncompleteListingError` could not carry `unknown_sections` until 0.23.0 — a field that looked answered and was not:** it is inherited from `ParseError`, but the subclass's `__init__` never accepted it, so it was **always `[]`**. Anyone who inspected it concluded "no unrecognised headings" from a value that had never been populated. Fixed by accepting and forwarding it; a page can lose every row to a missing link *and* carry a heading nobody recognises.
- **A SLICE of a `SecDocumentList` carries the accounting of the WHOLE CALL, not of the slice** — deliberate, and the one thing about the 0.24.0 redesign that is not guessable: `docs[0:0]` still reports the rows the *listing* lost. It is the rule `filter()` has followed since 0.22.0 — narrowing a result must never hide a loss from exactly the caller who narrowed it — and `reported_counts` behaves the same way (a `year` filter does not narrow it, because it describes what the **site** said each section holds, which no client-side filter can change). The failed-code WARNING that existed because "a log line cannot be sliced away" is kept even though slicing no longer drops anything: it is now redundancy rather than the only carrier.
- **`no_href` was three different things, and only one is a defect:** a dropped SEC listing row is a `ไม่พบข้อมูล`/`Data not found` **placeholder** (the site saying the section is empty), a "display all results" **ViewMore navigation row** (how a long section truncates — 24% of live sections), or a **real data row whose download link is gone** (`no_link`). They shared one counter, which is why P1 could not be escalated: any rule strict enough to catch a genuine loss also fired on every truncated section. Split (`ListingAccounting.placeholders`/`navigation`/`no_link`), `no_link` is **0 on every real page captured** and non-zero only on a page derived to exhibit the bug — so it can be escalated without a record-count marker at all. `_MapResult.no_href` is kept as the sum of the three; **branch on `accounting.no_link`, never on `no_href`** (it is non-zero on perfectly healthy pages).
- **Two cross-checks on a SEC listing, and they answer different questions:** `completeness()`/`reported_counts` compares what you hold against **the number the site printed** — a shortfall there is usually legitimate "view more" truncation, so it is reported and never raised. `docs.accounting` is **ours**: what the parser did with each row it received. A shortfall is a maybe; `accounting.no_link > 0` is always a loss. Do not fold one into the other.
- **`IncompleteListingError` fires only on a TOTAL loss:** rows classified fine and *every* usable one was dropped for want of a download link. A **partial** loss warns and lands on `accounting.no_link` instead — raising there would turn one bad row in a 200-row listing into no listing at all, and unlike a total loss a partial one is visible in the return value. Same severity ladder as the 0.21.0 `ParseError` for unrecognised headings, and it is a `ParseError` subclass so `except ParseError`/`except FetchError` keep working. The escalation is scoped to the **requested** categories (a single `FS` search returns three sections) — the same principle PR #125 applied to `completeness()`.
- **An unmapped COLUMN is reported, never raised — and the ignore-list is 5 entries, not 13:** the issue that reported this measured "100% of sections carry an unmapped header", but that count includes the revision-tracking sections, **whose rows are skipped before a single cell is read**. Restricted to sections actually read, the whole corpus serves exactly six unmapped headers, five of which have no model field (`Details`, `รายละเอียด`, `Link`, `Time`, `เวลา` → `_IGNORED_HEADERS`) and the sixth was the real loss (`วันที่ได้รับข้อมูล`, now mapped). So the corpus is 100% clean and the first header this check ever names will be a genuine site change. It **warns**, because an unmodelled column is "the site has more than we model", not lost data — raising would turn a cosmetic change into an outage. Do **not** add the revision-section headers (`Order Date`, `Company Name`, `ชื่อบริษัท`, …) to the ignore-list: they never reach the check, and listing them would make it look broader than it is.
- **`download_all` returns a `DownloadResult`, not a bare list — a partial batch used to be shaped like a complete one:** with `continue_on_error=True` (still the default) a failure became `None` and was filtered out, so the difference between "I downloaded the filings" and "I downloaded some of the filings" existed only in a log line. `DownloadResult` **is** a `list[DownloadedFile]` (same trick as `SecDocumentList`), so `len()`/iteration/indexing/pass-through are unchanged; it additionally carries `.failed` (target, source document, error, error type), `.requested` and `.is_complete`. `continue_on_error=False` still propagates the first failure.
- **Form 59: the named executive is the REPORTER, not necessarily who traded.** The `ชื่อผู้บริหาร` column is who filed; a row can be a trade by a spouse, a minor child or a family company, named in parentheses in the relationship cell and identified by the link's `executor` id (`CTRL_P_`/`TEMP_P_` person, `CTRL_C_`/`TEMP_C_` company). Blank ids exist (`reporter=CTRL_P_ ` ×137, `executor= __ ` ×29 in the full history) and become `None`. Keep `reporter_*` and `executor_*` apart; `is_self` is `None` when an id is missing.
- **Form 59 duplicates — the final rule (decided 2026-10-08), and a counterexample that looks identical.** A row is a copy when (1) **holdings** match (both rows' reports: symbol, security type, date, qty, holding before and after), or (2) the same non-blank **executor** id, a **different** non-blank reporter, and the same symbol/security type/date/qty/price/method. `duplicate_basis` is `"holdings"`, `"executor_own_row"` (rule 2 where the executor filed their own row: the spouse case, SPALI; renamed from `rule_5c` before release so an external agent can read it) or `"executor"` (rule 2 otherwise: STX, one company reported by two executives). **Rows from the same reporter are never merged by rule 2**, and rule 2 pairs one-to-one. `holding_conflict` is **`bool | None`**: True when rule 2 merged rows whose holdings differ (STX: a constant 70,000 apart; the merge stands), False when both reports are known and agree (always for basis `holdings`), **None when a report is missing and on originals — never False for "unknown"**. The counterexample: KCG 2026-09-14, the reporter's own row and his `TEMP_P_` spouse's, both 5,000 @ 9.95, are **two trades** (holdings 2,515,000 → 2,520,000 vs 910,000 → 915,000; different executors, so no rule merges them). All 28 September 2026 pairs are pinned with and without reports in `test_executive_trades.py`. CREDIT's own-plus-spouse pair (two `CTRL_P_` ids, identical holdings from 0) is a copy **only** with reports; its same-reporter double filing (165104_2_1 / 165237_3_1, holdings 220,000 vs 270,000) is never merged — so that trade counts twice, by design of the same-reporter rule; `economic_trades()`'s docstring and the service doc say so. Never drop rows.
- **Form 59 revoked filings stay in the listing — 4.8% of all rows.** Markup: `<span style="text-decoration: line-through">82,000</span><br/>Revoked by Reporter` (English on BOTH pages). They are re-filing chains (MRDIYT filed the same trades in four batches; three revoked), so a parser that reads only the number counts one trade up to four times. `is_revoked` keeps them visible; a struck quantity without that exact note raises (format change). The detail API's `RecordStatus` (NORMAL/EFFECTED/EDITED/CANCELED) does **not** mirror the listing's flag one-to-one: CANCELED was revoked in the listing 2/2, but 3 revoked rows showed NORMAL/EFFECTED. Observed 2026-10-08: every non-NORMAL status (7) sat on a trade the same reporter had already filed in an earlier batch — amendment states (EDITED changed, CANCELED withdrawn, EFFECTED carried along; EFFECTED rows are live 2 of 4, so **not** void). `_is_void` = revoked **or** a linked CANCELED transaction; `economic_trades()` and `to_table()` skip both.
- **Form 59: the SEC changed the listing between 2026-10-07 and 2026-12-29, in four ways, and three of them fail SILENTLY if handled carelessly.** Checked on 2,341 live rows (2026-12-31) and by joining 777 September rows with October's capture on transId (no other field differed).
  - **Column 9 was RENAMED, not moved** (`หมายเหตุ`/`Remark` → `รายละเอียด`/`Link`), and a tenth, `หมายเหตุการเผยแพร่`/`Public Remark`, was added (blank on every row seen). Older filings without a link still carry the filer's remark in column 9, so it keeps the key `remark`; mapping `remark` to the new column by its header would lose every remark.
  - **Prices show 3 dp on rows that link a report** (2,196 of 2,196) and 2 dp on older unlinked rows (49 of 49), on the same page. `_price_matches` therefore rounds the filed price to the precision the page SHOWS (`detail.quantize(listing)`); a fixed 2 dp would leave about 5% of rows without their detail.
  - **A merged-away company can have an EMPTY symbol**: GULF Energy read `บมจ.(GULF)` in October and `บมจ.()` in December. `symbol` is then `""`; raising would fail any window holding one of its 110 rows. A cell with no `( )` at all still raises.
  - Rows also change after the fact: CREDIT revoked two September filings between the captures, which turned their copies into originals. A fixture is a dated capture, not the current state.
  - The first three were found because a contributor reported the layout (PR #236). `/r59/publicapi/report` answered SEC's maintenance page (HTTP 200, HTML) that evening, so details were NOT re-verified live.
- **Form 59: the search postback shows at most 100 rows; use the ViewMore GET — and never undated.** The postback states the true total (`จำนวนรายการที่พบ 112 รายการ`) but renders 100, with a "คลิกดูผลการค้นหาทั้งหมด" (show all results) link to `/public/idisc/{lang}/ViewMore/r59-2` — a plain GET (no 152 KB VIEWSTATE) that returned every row for every window probed (up to 7,651 dated, 91,245 undated). Its dates are **CE yyyyMMdd in both languages** (the Thai form itself takes B.E.). An **undated** ViewMore URL returns the whole database (70 MB, 42 s): `_viewmore_url` raises without both dates, by design — do not "relax" it. The 3-year limit the page mentions is not enforced (2011 rows come back).
- **Form 59: "today" is not the site's default page.** The default GET lists what SEC *recorded into the system* today, only trades ≤ 1 month old; no form option or URL reproduces it for another day. `get_executive_trades()` defaults to the **received** date instead (2026-10-07: 27 default rows vs 21 received, 18 in common). Weekends are not empty (a Sunday had 1 receipt). Today's received set can grow intraday.
- **Form 59 detail: the listing's transId does NOT index the report's TransactionList.** The JSON API orders transactions by date; transId seq follows entry order (PEACE batch 592000452610: 6 of 53 matched by position). `_link_details` matches on (date, qty, method, security type, price within the listing's own rounding) + reporter name, unique keys only; ~1.3% of linked rows share a key inside their batch and stay `detail=None` (`detail_unmatched`). The listing `price` is rounded (8.73 for a filed 8.7333) — the detail's `avg_price` is not. BatchNo looks like `592` + seq + yymm and matched SubmitDate on 42/42 reports, but one listing batchNo has "mm" = 33, so the pattern is **not** encoded anywhere.
- **The SEC listing summary log is derived from the accounting, and its LEVEL is load-bearing:** `Listed 0 SEC document(s)` used to be the same sentence at the same level as a complete success, with the contradicting number already in scope three lines above. Now: a lossy parse → WARNING; a shortfall **with** `follow_view_more=True` → WARNING (the ViewMore page should have returned the section in full, so nothing is left to explain the gap); a shortfall with `follow_view_more=False` → INFO (that truncation is what the caller asked for — warning about it trains people to ignore warnings). This WARNING is not theoretical: it is what surfaced the unmapped `fs-r561`/`fs-r562` slugs (closed in 0.22.2, see above) — a downstream consumer read the shortfall out of `completeness()` and reported it.

---

*This file should be kept up-to-date as the project evolves.*

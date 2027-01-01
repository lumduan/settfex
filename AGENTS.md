# AGENTS.md — calling settfex from an AI agent

**settfex** fetches real-time and historical data from the **Stock Exchange of Thailand (SET)**,
the **Thailand Futures Exchange (TFEX)**, the **Thai SEC** filing system, and the **Bank of
Thailand (BOT) API** (1.0.0; each user brings their own free tokens). The ThaiBMA service was
removed in 1.0.0: that website forbids automated access.

This file is for an agent **calling** the library. If you are **changing** the library, read
[`CLAUDE.md`](CLAUDE.md) instead — it carries the architecture, service-design rules and the full
Known Gotchas list. To cut a release, see [`RELEASING.md`](RELEASING.md).

---

## Start here

```bash
pip install settfex                 # core
pip install "settfex[dataframe]"    # + pandas, for every .to_dataframe() helper
```

```python
from settfex.services.set import get_highlight_data

data = await get_highlight_data("CPALL")     # everything is async
print(data.market_cap, data.pe_ratio)
```

Four rules that cover most mistakes:

1. **Everything is `async`.** Every entry point is a coroutine — `await` it. In a script, wrap in
   `asyncio.run(...)`; in Jupyter, bare `await` works.
2. **Call the flat `get_*()` functions.** They are the intended tool-calling layer and return
   validated Pydantic models.
3. **Import from `settfex.services.set`, not `settfex`** — see the trap immediately below.
4. **Never pass cookies, headers or a session.** Bot-detection bypass and cookie warming are
   automatic. There is no auth and no API key. Requests are paced for you: at most 2 a second to
   each of SET, TFEX and Settrade (2.2.0), so 100 symbols take about 50 seconds. Do not put a short
   timeout of your own around a loop.

### ⚠️ The top-level package is a *subset*

`settfex` re-exports only 24 functions; `settfex.services.set` exposes 43. These are **not** at
top level and will raise `ImportError` if you guess:

`get_balance_sheet`, `get_income_statement`, `get_cash_flow`, `get_trading_stats`,
`get_price_performance`, `get_corporate_actions`, `get_nvdr_holder_data`,
`get_board_of_directors`, `get_shareholder_data`, `get_latest_price`, `get_chart_quotation`,
`get_latest_historical_trading`, `get_index_*`, and the whole earnings-call family.

**Always import from the service package** — `settfex.services.set`, `.tfex`, `.sec`,
`.bot`. It is a superset of the top level in every case.

### The three tiers

| Tier | Returns | Use when |
|---|---|---|
| `get_*(...)` | validated Pydantic model | **default — this is the agent entry point** |
| `Service.fetch_*(...)` | same model, reusable service instance | many calls, or a custom `FetcherConfig` |
| `Service.fetch_*_raw(...)` | raw `dict` | debugging, or a field the model doesn't expose yet |

Do not reach for `fetch_*_raw()` to "be safe" — the model is the safer surface.

---

## Service map

Common arguments: `symbol: str` is case-insensitive (auto-uppercased); `lang: "en" | "th"` also
accepts `english`/`thai`; `config: FetcherConfig | None` tunes timeout/retries.

### SET equities — `from settfex.services.set import ...`

| I want… | Call | Returns |
|---|---|---|
| every listed stock | `get_stock_list()` | `StockListResponse` (filter by market/industry/index/asset type) |
| valuation snapshot (P/E, P/B, market cap, yield, beta) | `get_highlight_data(symbol, lang)` | `StockHighlightData` |
| listing details, ISIN, foreign limits | `get_profile(symbol, lang)` | `StockProfile` |
| company info, ESG/CG scores, management | `get_company_profile(symbol, lang)` | `CompanyProfile` |
| dividends (XD), shareholder meetings | `get_corporate_actions(symbol, lang)` | `list[CorporateAction]` |
| major shareholders, free float | `get_shareholder_data(symbol, lang)` | `ShareholderData` |
| NVDR ownership | `get_nvdr_holder_data(symbol, lang)` | `NVDRHolderData` |
| directors and officers | `get_board_of_directors(symbol, lang)` | `list[Director]` |
| trading stats over YTD…1Y | `get_trading_stats(symbol, lang)` | `list[TradingStat]` |
| stock vs sector vs market returns | `get_price_performance(symbol, lang)` | `PricePerformanceData` |
| financial statements | `get_balance_sheet` / `get_income_statement` / `get_cash_flow` `(symbol, lang)` | `list[...]`, multi-period |
| **latest traded price** | `get_latest_price(symbol)` | `Quotation` (DRs too: SET's own traded price) |
| intraday / historical price series | `get_chart_quotation(symbol, period="1D")` | `ChartQuotation` — deepest is `period="1Y"` (daily closes + volume/value); `3Y`/`5Y`/`MAX` → HTTP 400. On daily periods `change`/`percent_change` are vs the window's `prior`, NOT day over day — compute returns from consecutive prices |
| last completed session OHLCV | `get_latest_historical_trading(symbol)` | `LatestHistoricalTrading` |
| **is it suspended? trading signs** (SP/NC/NP/CB/XD…), live quote block, best bid/offer | `get_stock_info(symbol)` | `StockInfo` — `.signs`, `.is_suspended`, `.has_sign()` |
| company news & disclosures | `get_news(lang, symbol, from_date, to_date, keyword)` | `NewsSearchResponse` |
| one news item's attachment (0.30.0) | `get_news_detail(item_or_id, symbol=, lang=)` | `NewsDetail` (`.download_url`, `.file_path`) — when two `financial-statement` items fit (a re-post headed "(Revised Notes)"/"(Edited …)"), match `.file_path`; never pick by position |
| market-closure calendar | `get_holidays(year, lang)` | `HolidayCalendar` |
| earnings calls (OPPDAY) + YouTube | `get_earnings_calls(...)`, `get_all_earnings_calls(...)`, `get_earnings_call_detail(id)`, `get_earnings_call_transcript(id)` | calendar entries, Thai transcripts |
| **analyst target prices & research PDFs** | `get_analyst_consensus(symbol)` | `AnalystConsensus` |
| **buy/hold/sell counts** (one stock, or the whole market) | `get_consensus_overall(symbol=None, lang)` | `ConsensusOverallResponse` |
| both consensus tables as DataFrames | `get_analyst_consensus_dataframes(symbol)` | `(stats_df, brokers_df)` |
| DR issuer / underlying / ratio | `get_dr_profile(symbol, lang)` | `DrProfile` |

Indices: `get_index_list(lang)`, `get_index_info(symbol, lang)`,
`get_index_composition(symbol, lang)` (constituents), `get_index_latest_price(symbol)`.

### TFEX — `from settfex.services.tfex import ...`

| I want… | Call |
|---|---|
| all futures/options series | `get_series_list()` |
| settlement, margin (IM/MM), days to maturity | `get_trading_statistics(symbol)` |
| the underlying's spot price | `get_underlying_price(symbol)` |

### Thai SEC filings — `from settfex.services.sec import ...`

| I want… | Call |
|---|---|
| resolve a company to its SEC id | `resolve_company(query, lang, allow_name_match=False)` |
| list filings (financial statements, 56-1, 56-2, ratios, MD&A) | `get_sec_documents(query, types=..., from_date=..., to_date=...)` |
| download the actual file(s) | `download_sec_document(target)` / `download_sec_documents(targets)` |
| directors'/executives' trades (Form 59, แบบ 59) | `get_executive_trades(received_date=None, symbol=..., date_type=..., start=..., end=..., with_details=False)` |
| one Form 59 report with holdings before/after | `get_executive_trade_report(batch_no)` |

Dates here are **dd/mm/yyyy**. Pass a wide window to see full year history.

⚠️ **Not every SET symbol is an SEC issuer.** ETFs, warrants, DWs and `-F` foreign lines do not
file, so resolving one of them raises rather than guessing (0.24.0):

| outcome | exception | what to do |
|---|---|---|
| nothing matched | `CompanyNotFoundError` | report that no issuer exists; do not retry |
| several matched, none flagged | `AmbiguousCompanyError` | read `exc.candidates` (each a `CompanyMatch`) and ask which one, or pass an exact symbol |
| **exactly one matched, not flagged** | `AmbiguousCompanyError` | the site did not recognise your query as an *identifier*, so that row is a substring hit on a company **name**. If you meant a name, pass `allow_name_match=True`; if you meant a symbol, it is not an SEC issuer |

**Searching by company name?** Pass `allow_name_match=True` — a name never flags, so a name lookup
always lands in that third row:

```python
await get_sec_documents("CP ALL PUBLIC COMPANY LIMITED", allow_name_match=True)
await resolve_company("ปตท", allow_name_match=True)   # still raises: 17 candidates, none flagged
```

It only ever affects the **single**-candidate case. Several unflagged candidates stay ambiguous
whatever you intended.

Both are **`ValueError`s, not `FetchError`s**, because the request succeeded — retrying returns the
same answer forever, so `except FetchError: retry` must not be what catches them. Before 0.24.0 the
second case returned an arbitrary alphabetically-first company: `CHINA` (an ETF) resolved to
`ASEAN CHINA INVESTMENT FUND L.P.` and every filing listed under it was the wrong company's.

`lang="th"` works and returns the **Thai-language filing documents** — different files from the
English ones, not a translated index. Years and dates come back as **C.E.** in the model even
though the Thai page states them in the Buddhist era (`2568` → `2025`). Free-text cells
(`status`, `period`, `statement_type`, `company_name`) stay in the page's own language, so compare
on `year`/`as_of`/`category`, never on those.

**Before concluding an issuer filed nothing, read the two cross-checks.** `docs.reported_counts` /
`docs.completeness()` is what the *site* said each section holds — a shortfall is usually a long
section truncated behind "view more", so pass `follow_view_more=True` (the default) and a wide date
window. `docs.accounting` is what the *parser* did with the rows it got: `accounting.has_losses`
is the one flag to branch on, `accounting.no_link` counts rows whose download link was missing, and
`accounting.unmapped_headers` names columns the site serves that this library does not model. A
listing where **every** usable row was lost raises `IncompleteListingError` rather than returning
`[]`, so an empty list you actually receive means an empty result. The same now holds for the
transport: a failed request raises `FetchError`, and a body that is not a listing page raises
`ParseError`, instead of parsing to zero rows and looking like "this issuer filed nothing".

Two things deliberately do **not** raise. A broken "display all results" page: that section keeps
its truncated inline rows and the shortfall shows in `completeness()`. And **one failing report
code**: the others keep their documents, and the failure is recorded on
`docs.accounting.failed_codes` (with a WARNING). So after a call that returned normally, check
`docs.accounting.has_losses` before treating the result as complete — an exception is no longer how
a partial failure announces itself. `repr(docs)` states it too.

As of 2026-09-20 SEC's Thai `fs-kf` page answers HTTP 500, which is an upstream bug, not a settfex
one; it shows up as a `key_financial_ratio` shortfall on Thai listings.

As of 0.24.0 `SecDocumentList` is a **Pydantic model** `{documents, accounting, reported_counts}`
that still iterates, indexes and slices like the list it used to be — and a **slice keeps the
accounting** (of the whole call, not of the slice). So `model_dump()` and JSON carry the
completeness signal, which matters here more than anywhere: what you receive from a tool call is
JSON, so a signal that does not serialize does not reach you at all.

⚠️ `isinstance(docs, list)` is now `False` — it fails *silently*, by taking the other branch. Use
`docs.documents` where a real list is needed. `sorted(docs)` and `list(docs)` still give plain
lists, so sort `docs.documents`.

⚠️ A section whose "display all results" page failed lands on `accounting.degraded_sections` and
sets `has_losses` — that is how the live Thai `fs-kf` HTTP 500 above surfaces.

`download_sec_documents(...)` returns a `DownloadResult` — a list of the files that downloaded,
which also carries `.failed` (each with its target and reason) and `.is_complete`. Check it before
reporting a batch as done; dead links on the SEC host arrive as HTML under HTTP 200, not as errors.
Also a Pydantic model since 0.24.0 (`{files, failed, requested}` + computed `is_complete`), so the
failure report survives `model_dump()` and slicing. ⚠️ `isinstance(files, list)` is `False`; use
`files.files`.

**Form 59 (executive trades) — four traps before you count anything:**

- **`reporter_name` is who FILED, not who traded.** The trader is `executor_name` / `executor_id`
  (a spouse, a minor child, a family company). `is_self` says whether they are the same.
- **One trade can be listed twice**: by both spouses when both are executives, or by two executives
  for one company they control. The copy has `duplicate_of`; `duplicate_basis` says why
  (`holdings` / `executor_own_row` / `executor`). `holding_conflict` is True when the two filings
  disagree on the holdings, False when both are known and agree, and **None when unknown** (a
  report was not fetched) — never read None as "no conflict". Rows are never dropped.
- **Revoked filings stay listed** (`is_revoked=True`, about 5% of rows, mostly re-filings); with
  `with_details=True` a transaction its report marks `CANCELED` is void too.
- So **count on `result.economic_trades()`**, which drops copies and void rows. `to_table()`
  already skips void rows. **Known overcount:** a trade the same reporter filed twice in different
  batches, with the first left live, is counted twice (duplicates are never merged within one
  reporter). Example: CREDIT 2026-09-28, 10,000 shares, rows 165104_2_1 and 165237_3_1.

With no arguments `get_executive_trades()` returns what SEC **received today**, which is not the
site's default page (that one shows what was *recorded* today), and today's set can still grow.
The listing `price` is rounded (3 dp, or 2 dp on older filings), and `symbol` is `""` for a company
merged away (read `company_name`); `with_details=True` (at most 100 reports per call) adds
`detail.avg_price` at full precision and the holdings. A page whose stated count differs from its
rows raises `ParseError`, so a result you receive is complete. A method label the library does not
know shows `side="other"` and is counted on `result.unknown_labels`.

**Form 59 recipes — question → call → what to read:**

| Question | Call | Read |
|---|---|---|
| Which executives reported trades today? | `get_executive_trades()` | `.economic_trades()`; `.to_table()` for a ready Thai summary |
| Did insiders of X buy or sell recently? | `get_executive_trades(symbol="X", date_type="transaction", start="YYYY-MM-DD", end="YYYY-MM-DD")` | `side` and `quantity` of each row in `.economic_trades()` |
| What did the executive hold after the trade? | add `with_details=True`, or `get_executive_trade_report(row.batch_no)` | `row.detail.holding_before` / `holding_after` |
| The exact average price | `with_details=True` | `row.detail.avg_price` (the listing's `price` is rounded) |
| On-exchange or off? Who received a transfer? | `with_details=True` | `row.detail.market_source`, `row.detail.counterparty` |

Dates here are **ISO `YYYY-MM-DD`** strings or `date` objects. This is unlike `get_sec_documents`,
which takes dd/mm/yyyy. Keep windows to what the question needs: anything over 366 days is fetched
in several requests, and `with_details=True` sends one request per report, at most 100.

```python
from settfex.services.sec import get_executive_trades

result = await get_executive_trades(symbol="PANEL", date_type="transaction",
                                    start="2026-09-01", end="2026-09-30")
trades = result.economic_trades()             # copies and revoked/cancelled filings removed
bought = sum(t.quantity for t in trades if t.side == "buy" and t.security_type == "หุ้นสามัญ")
sold = sum(t.quantity for t in trades if t.side == "sell" and t.security_type == "หุ้นสามัญ")
```

Before you state a number from Form 59:
- **Count only `economic_trades()`.**
- **Never add quantities across security types**: shares, warrants and NVDRs are different
  instruments. Filter on `security_type`.
- **`transfer_in` / `transfer_out` are not market trades** (gifts to children, depositary moves).
  Report them separately.
- **Name the window and the date type** (received vs transaction), and say the count may include
  the known same-reporter re-filing overcount.
- **Read `holding_conflict is None` as "unknown"**, not as "no conflict".
- **With `with_details=True`, check `result.detail_failures` is empty** before relying on
  holdings. Rows of a failed report keep `detail=None`.

As JSON (`result.model_dump(mode="json")`), the completeness fields travel with the rows:
`reported_count`, `revoked_count`, `duplicate_count`, `unknown_labels`, `detail_unmatched` and
`detail_failures`.

### Bank of Thailand — `from settfex.services.bot import ...` (1.0.0)

**Needs the user's own tokens.** Each user registers free at https://portal.api.bot.or.th and gets
ONE token per product. settfex reads it from `token=`, then `BANK_OF_THAILAND_TOKEN_<PRODUCT>`,
then `BANK_OF_THAILAND_TOKEN`, then the same names in `.env`. With none, the call raises
`BotTokenMissingError` before any request; tell the user how to get one (README "Bank of
Thailand"). Never print a token.

| I want… | Call |
|---|---|
| the policy rate | `get_policy_rate()` → `.rate` (percent) |
| BIBOR (average, or per bank) | `get_bibor(start_date, end_date, average=True)` |
| deposit / loan rates | `get_deposit_rates(...)`, `get_loan_rates(...)` |
| interbank rates (O/N...) | `get_interbank_rates(start_date, end_date, term=)` |
| any statistics series (THOR, government yields...) | `get_stat_observations(series_code, start_date)`; codes in `KNOWN_SERIES`; `search_stat_series(keyword)` |
| THB exchange rates | `get_exchange_rates(frequency, start, end, currency=)`, `get_reference_rates(...)` |
| debt securities auctions | `get_bond_auction_results(start_date, end_date)` |
| bank holidays (NOT the SET calendar) | `get_financial_institution_holidays(year)` |
| is a firm licensed by BOT? | `search_licensed_entities(keyword)`, `get_licensed_entity(id)` |

Results are `BotReport` objects. Read `.rows`, and check `.has_values`: some tables answer 200 with
empty rows. Values are numbers, or `None` where BOT sent `""`.

### Facades, when you need several things about one subject

```python
from settfex.services.set import Stock, SetIndex
from settfex.services.sec import SecCompany
from settfex.services.bot import BankOfThailand

stock = Stock("CPALL")           # .get_highlight_data() .get_profile() .get_latest_price()
                                 # .get_news() .get_asset_type() .get_analyst_consensus()
                                 # .get_info() .get_signs() .is_suspended() ...
index = SetIndex("SET50")        # .get_info() .get_constituents() .get_latest_price()
sec = SecCompany("CPALL")        # .list_documents() .download_all()
bot = BankOfThailand()           # .interest_rates .statistics .exchange_rates .debt_securities
                                 # .holidays .licenses  (each user's own tokens)
```

Not every service has a `Stock` accessor — financials, trading stats, price performance,
corporate actions, NVDR holders and the board list are reached through their module-level
`get_*()` functions.

---

## Traps that make an agent answer *wrongly*

These are live-probed behaviours, not theory. Each one returns a plausible-looking result while
being wrong, so none of them will announce itself.

### Errors that do not mean what their status code says

| Behaviour | What you must do |
|---|---|
| **Analyst consensus answers an uncovered symbol with HTTP 500, not 404** — and "uncovered" includes perfectly valid SET stocks (`ABICO`), DRs (`GOOG80`) and warrants (`JAS-W4`) | catch **`NotFoundError` first**: since 0.25.0 a symbol that is not listed on SET raises `SymbolNotFoundError` (with `.suggestion`). What still arrives as a plain `FetchError(500)` is a listed symbol with no coverage — report "no analyst coverage", and **do not** retry it as a typo |
| **The DR-profile endpoint 404s for every non-DR symbol**, including `CPALL` | a 404 here means "not a DR", not "unknown symbol" |
| **The consensus summary cannot tell "unknown" from "uncovered" by itself**: both are HTTP 200 with `overall: []`. Since 0.26.0 an unlisted symbol raises `SymbolNotFoundError` | catch `NotFoundError` (do not retry); `count == 0` now means a listed symbol with no analyst coverage |
| **The holiday endpoint returns HTTP 401 for any year but the current one** — and transiently on valid requests too | do not treat 401 as auth failure; there is no auth |

### Values that are placeholders, not data

| Behaviour | What you must do |
|---|---|
| **A listed stock nobody covers returns `0.0` for every consensus aggregate**, not `null` | check `AnalystConsensus.has_coverage` first. Never report a `0.0` target price as an estimate |
| **A missing value in a `to_dataframe()` string column is `NaN` on pandas 3, `None` on pandas 2** — settfex supports both, so this depends on the installed pandas | test with `pd.isna(value)`, never `value is None`. Serialise with `df.to_json()` — `json.dumps(df.to_dict("records"))` emits a bare `NaN`, which is not valid JSON |

### Units and formats

| Behaviour | What you must do |
|---|---|
| **Analyst-consensus net profit is in MILLION baht**; `*_div` is a dividend **yield in percent**, not baht per share | label your output accordingly |
| **News dates are `dd/MM/yyyy` ONLY** — an ISO date returns HTTP 400 | pass a `datetime.date`, which the service converts for you |
| **News history is a rolling 1826 days (~5 years)** | a `from_date` older than that fails the whole request; it does not clip |
| **Index endpoints use `?language=`, stock endpoints use `?lang=`** | you never build URLs yourself — but if you drop to raw HTTP, the wrong one silently returns the wrong language |

### Results that are correct but not what they look like

| Behaviour | What you must do |
|---|---|
| **There is no DR fair-value ("indicative") price in settfex since 2.0.0** — SET publishes none, and the third-party source was removed. `get_dr_indicative_price` no longer exists; `Stock.get_latest_price()` is the DR's SET-traded price, and `prefer_dr_indicative` is accepted but ignored (DeprecationWarning) | price a DR from its SET trade; do not pass `prefer_dr_indicative` |
| **A consensus aggregate row is not any one broker's row** — every column is aggregated independently. `high.target_price` and `high.target_price_change` came from *different* brokers in a live probe | never reconstruct one field from another across an aggregate row |
| **`HolidayCalendar.is_holiday()` is not "is the market open"** — weekends are absent from the payload | combine it with a weekday check |
| **`SET` and `mai` have no constituent list** (HTTP 404) | query a sub-index such as `SET50`, a sector, or an industry |
| **The analyst-consensus table endpoint ignores `?lang=`** | there is no Thai version; `recommend` is broker-supplied English free text |
| **The stock LIST carries no trading sign** — `remark` is `""` on all 3,954 rows | a symbol's SP/NC/NP status comes from `get_stock_info(symbol)`, never from the list |
| **`sign` packs several codes into one string** (`"SP, CB, CS, CC"`) — only 1 of 28 suspended stocks had a bare `"SP"` | test with `.has_sign("SP")` or `"SP" in .signs`, never `sign == "SP"` |
| **`market_status` says `'Closed'` for every symbol after hours** — it is not a suspension flag | use `.is_suspended`, which reads the per-symbol sign |
| **A suspended symbol returns HTTP 200 with `last`/OHLC/volume all `null`** and an empty book | that is data, not an error; quote `.prior` as its last known price |
| **A market-wide sign scan via index compositions sees COMMON STOCKS only** (929 of 3,954 symbols) | suspended warrants/DWs/DRs are invisible to it — check those with `get_stock_info()` |
| **A SET financial statement's `download_url` is the same zip as SEC's `Download?FILEID=`** (identical bytes), but the SET API lists only **five periods** | for older periods or other filing types use `get_sec_documents()`. While the SEC listing raises `BotChallengeError`, the SET link still serves the latest statements |
| **A BOT table can answer 200 with rows but no data**: external rates, spot rate, swap points and THB implied rates have been empty since 2024-12-27 | check `report.has_values`, not `len(report)` |
| **BOT rates are in PERCENT, not fractions**: BIBOR `1.15` is 1.15 %; a THOR or yield `StatObservation.value` of `0.99566` is 0.99566 % (`StatSeries.unit_eng == "Percent"`) | divide by 100 before using it as a fraction |
| **BOT government T-bill/bond yields are MONTHLY averages**, and `search_stat_series` lists discontinued codes first | for a daily short rate use THOR (`KNOWN_SERIES["thor"]`) or BIBOR; check a code's `observation_end` |
| **An SEC download can come from SET (0.29.0):** when SEC cannot serve a `dat/news/` or `dat/f56/` file, SET's identical copy is fetched and `DownloadedFile.source == "set_weblink"` | quote `source` / `fallback_reason` when provenance matters; pass `set_fallback=False` if the bytes must come from SEC |

---

## Errors you should expect

Everything is importable from one place:

```python
from settfex.exceptions import (
    # --- the cross-cutting catch: a name that does not exist (0.25.0) ---
    NotFoundError,           # base of Symbol-, Series- AND CompanyNotFoundError; never retry
    # --- the FETCH family: `except FetchError` catches all of these ---
    FetchError,              # HTTP/transport failure; carries .status_code and .symbol
    HTTPStatusError,         # a non-2xx, with .url and .report_code as data
    SeriesNotFoundError,     # TFEX 404: unknown series (0.27.0); an HTTPStatusError, never retry
    NewsNotFoundError,       # SET news detail 404: unknown news id (0.30.0); never retry
    UnexpectedPageError,     # a PAGE where a document was expected (0.26.0); carries the answer
    SoftNotFoundError,       # its "file not found" page — can be FALSE; NOT a NotFoundError
    OffHostRedirectError,    # an old-format download redirected to ANOTHER host (0.28.0); not followed
    SymbolNotFoundError,     # SET 404, or an unlisted analyst-consensus symbol; .suggestion
    BotAccessDeniedError,    # BOT refused the token for THIS product (each token is per product)
    BotApiError,             # BOT answered HTTP 200 with an error list (e.g. missing periods)
    BotSeriesNotFoundError,  # BOT Statistics: unknown series code (HTTP 200, all null); never retry
    ParseError,              # a response arrived intact and could not be mapped
    IncompleteListingError,  # a ParseError: rows classified, then every one was lost
    # --- INPUT errors: ValueErrors, NOT caught by `except FetchError` ---
    CompanyNotFoundError,    # SEC: the search ran and matched no issuer
    AmbiguousCompanyError,   # SEC: several matched, none flagged; carries .candidates
    InvalidSymbolError,      # empty symbol — raised before any request
    InvalidLanguageError,    # unrecognized lang
    InvalidDateError,        # malformed date string — raised before any request
    BotTokenMissingError,    # no BOT token for that product — tell the user how to get one
)
from settfex.utils.parsing import (
    ResponseParseError,      # also a ParseError since 0.24.0
    BlockedError,            # a WAF block page (0.25.0): stop, never retry; an UnexpectedPageError
    BotChallengeError,       # a bot-management CHALLENGE page (Akamai, 0.28.0): a BlockedError; never solved
    BlockedStatusError,      # SET/TFEX/Settrade refused the session, HTTP 403/452 (2.1.0): a BlockedError
                             #   AND an HTTPStatusError; stop, never retry
)
```

**The split is the thing to internalise: a `FetchError` may be worth retrying; a `ValueError`
never is.** An input error means the request *succeeded* and your argument was wrong, so a retry
loop on one spins forever. `InvalidSymbolError`, `InvalidLanguageError` and `InvalidDateError` are
raised before any network call at all.

⚠️ Several "not found" types still coexist. A SET 404 is a `SymbolNotFoundError` (a `FetchError`);
an unknown TFEX series is a `SeriesNotFoundError` (an `HTTPStatusError`, since 0.27.0; before that
a plain `HTTPStatusError(404)` that `except NotFoundError` missed); the SEC equivalent is a
`CompanyNotFoundError` (a `ValueError`). All of them are also a **`NotFoundError`**. Catch that
one, and catch it **before** `FetchError`: a `SymbolNotFoundError` or `SeriesNotFoundError` is a
`FetchError` too, and a retry handler would otherwise retry a typo forever:

```python
try:
    data = await get_highlight_data(symbol)
except NotFoundError:
    ...          # the name does not exist: fix the input, never retry
except FetchError:
    ...          # upstream or transient: a retry may help
```

Neither class moved family; taking `SymbolNotFoundError` out of `FetchError` would break existing
handlers, so that is a 1.0 decision, tracked on #135.

⚠️ A **WAF block page** raises **`BlockedError`** (0.25.0) — **stop and back off; never retry**,
because every further request deepens the block. It is a `ResponseParseError` subclass so older
handlers still catch it, which also makes it a `ValueError`: catch `BlockedError` **before**
`ValueError` if you treat `ValueError` as bad input.

**SET, TFEX and Settrade refuse a session with Incapsula's page: `BlockedStatusError` (2.1.0)**, an
HTTP 403/452 that is both a `BlockedError` and an `HTTPStatusError`. In a loop over symbols, catch
`BlockedError` and **break**: the next symbol gets the same answer. Its `symbol` is `None`; use
`.url`. A 403 **without** that page is still a plain `FetchError`/`HTTPStatusError`.

**A download that answers with a page, not a file, says which page it was (0.26.0).** All three are
`UnexpectedPageError`s and carry the answer — `.status_code`, `.headers` (credentials removed),
`.body` (the first 8 KB), `.elapsed_seconds` — so you can decide from evidence, not from message
text:

| You caught | It means | Do |
|---|---|---|
| `BlockedError` | the WAF refused you | stop; back off for a long time; never retry soon |
| `SoftNotFoundError` | the host's "file not found" page | probably gone — but it has been **wrong** (sixty in a row, each slow, for files that existed). If it was slow (`.elapsed_seconds`) or many arrive together, retry later before recording it as gone. `.matched_marker` says which rule matched |
| `UnexpectedPageError` (itself) | any other page, e.g. an upstream error page | the source is degraded; try again later |

`download_all` keeps the kind on each failure: `FailedDownload.error_type` names the class and
`.status_code` the status. Since 0.29.0 these reach you for `dat/news/` / `dat/f56/` files only
when SET's copy failed too (see `exc.__notes__`), and every page error carries `set_cookie_names`:
cookie names only, never values.

---

### ⚠️ `get_holidays()` fails intermittently upstream

The SET holiday endpoint sometimes answers **HTTP 401 for the current year**, the only year it
serves. From 2026-09-20 settfex's own probes saw it repeatedly and reported it as a persistent
outage (issue #140). But a downstream poller running every 30 minutes succeeded at least once on
every LOGGED day from 2026-09-15 to 2026-11-02 (32 dates; days with no log carry no evidence either way), and all three calls on 2026-11-03 succeeded (2026: 20
holidays). So treat it as **available but unreliable**: a 401 can be an intermittent failure or an
unserved year, and the response looks the same in both cases.

How unreliable, measured over 72 h (2026-11-04 → 11-07, one attempt every 30 minutes): **13 of 145
calls succeeded (9%)**, but at least twice on every day, with a longest gap of 17 h. So **one call
usually fails**. Poll on a schedule and keep the last good calendar; never treat a single 401 as
"no holidays" or as an answer.

Since 0.24.1 a 401 fails **immediately** instead of retrying for ~128 s. Do not retry it in a
loop (the endpoint degrades under polling), and do not report a 401 as a library bug. Keep another
source for market closures if trading-day logic depends on it; `is_holiday()` never covered
weekends anyway.

## Run it, don't hand it over

If a command is non-privileged — `git`, `gh`, `uv`, tests, any read-only inspection — run it and
report the output. Do not end a report with a command for the human to run; they may be on a phone
and unable to run anything, and a claim nobody verified is not a finding. Only `sudo` and
infrastructure decisions belong to them.

## Timed instructions

If you are told to do something at a particular time, that instruction needs **a date, a clock time
and a timezone** — `2026-09-21 17:00 ICT`. Relative words (*today*, *tonight*, *after close*) are
ambiguous the moment a conversation spans midnight or is resumed later, and they give no signal
that they have gone stale.

**Check the current time before acting on one.** If the window has passed, say so and ask rather
than substituting the nearest equivalent — the reason a window was chosen (avoiding market hours,
avoiding another system's traffic) usually does not survive being moved by a day.

## Communication language

- All prose you write is in English: reports and chat replies to the operator, commit messages,
  PR descriptions, GitHub issues and comments, docs, ADRs, and code comments.
- Thai appears only as verbatim source data: document titles, labels (e.g. `สอบทาน`), company
  names, URLs, quoted page text, and fixture contents. Keep it exactly as the source has it —
  never translate or transliterate the data itself.
- When a Thai value's meaning matters to the reader, add an English gloss next to it:
  `สอบทาน` (reviewed).

## Working on the repo itself

```bash
uv sync                      # install (includes the dev group)
uv run pytest                # test suite
uv run ruff check .          # lint
uv run ruff format --check . # formatting — a SEPARATE gate; `ruff check` passing does not imply it
uv run mypy .                # type-check (strict)
```

CI runs all four. `ruff` also formats `.ipynb`, so example notebooks must satisfy it too
(`.md` files are deliberately excluded from ruff — do not remove `extend-exclude` from
`pyproject.toml`). Live-endpoint smoke probes exist as opt-in integration tests:
`uv run pytest -m integration --no-cov` (excluded from the default run; they hit the real
SET/TFEX/SEC hosts, and BOT when tokens are set — see the Dependency policy in `CLAUDE.md` for when they are mandatory).

Deeper context lives in [`CLAUDE.md`](CLAUDE.md) (architecture, service-design patterns, the
complete Known Gotchas list) and in per-service pages under
[`docs/settfex/services/`](docs/settfex/services/). Release steps are in
[`RELEASING.md`](RELEASING.md).

---

## Please note

settfex is **not officially affiliated** with SET or TFEX. It reads **public** market data.
Browser impersonation and session caching exist to access that public data reliably and to
*reduce* request volume (~25× fewer requests) — not to evade rate limits or terms of service.
Respect both.

**If you are sweeping many symbols, budget it.** These are other people's servers, and they push
back: a 929-symbol sweep at concurrency 8 drew connection resets and then a WAF block page — an
**HTTP 200 whose body reads `Request Rejected`** — for every request for about an hour
(2026-09-20). That was SEC, which settfex does **not** pace; SET, TFEX and Settrade are held to 2
requests a second (2.2.0). Use concurrency 1 with jittered pauses, decide a request budget before you start,
prefer a stratified sample over a census, and **stop at the first block signal** rather than
retrying into it.

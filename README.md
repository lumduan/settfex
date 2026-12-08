# settfex

> Your friendly Python library for fetching Thai stock market data 🇹🇭

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

**settfex** makes it super easy to get stock market data from the Stock Exchange of Thailand (SET) and Thailand Futures Exchange (TFEX). Whether you're building a trading bot, doing market analysis, or just curious about Thai stocks, we've got you covered!

Every service also exposes flat `get_*()` convenience functions that return typed Pydantic models — a clean fit for AI/LLM tool-calling and agent workflows.

## ⚡ Quick Install

settfex is installed from its GitHub repository; it is not published on PyPI. Installing needs
read access to `lumduan/settfex` over SSH (an SSH key on a collaborator's GitHub account, or a
read-only deploy key). Pin a release tag, for example `v2.0.1`:

```bash
uv add "git+ssh://git@github.com/lumduan/settfex.git" --tag v2.0.1
# or
pip install "settfex @ git+ssh://git@github.com/lumduan/settfex.git@v2.0.1"
```

**Optional**: To run the Jupyter notebook examples, install the `examples` extra:

```bash
pip install "settfex[examples] @ git+ssh://git@github.com/lumduan/settfex.git@v2.0.1"
```

This includes pandas, matplotlib, and jupyter notebook support.

## Logging

settfex is **silent by default** — it installs no loguru handlers and emits no records until you
ask. Importing settfex will never touch logging you have already configured.

```python
import settfex                    # import FIRST — see the note below
from loguru import logger

logger.enable("settfex")          # settfex's records flow through YOUR sinks, in YOUR format
```

> ⚠️ **`logger.enable("settfex")` must come AFTER `import settfex`.** settfex disables itself at
> import, and in loguru the later call wins — so an `enable()` issued at application startup, with
> settfex imported lazily later, is **silently undone** by that import. Nothing raises; the logs
> simply never appear.


Or let settfex configure logging for you (useful in a script or notebook):

```python
from settfex.utils.logging import setup_logger
setup_logger(level="INFO")
setup_logger(level="DEBUG", log_file="logs/settfex.log")
```

⚠️ `setup_logger()` installs **unfiltered** sinks: they receive every record in the process,
including your application's, rendered in settfex's format. If your app already configures loguru,
use `logger.enable("settfex")` instead.

> Before 0.24.2, importing settfex deleted every loguru handler in the process — see
> [#146](https://github.com/lumduan/settfex/issues/146). Errors have always been raised as
> exceptions; only whether settfex *prints* has changed.

### Forwarding settfex's logs to stdlib `logging`

settfex uses loguru. If your application uses the standard library, bridge them with a sink —
this stays in your code rather than in the library, so settfex imposes nothing:

```python
import logging
from loguru import logger

class _ToStdlib(logging.Handler):
    pass

def _sink(message):
    record = message.record
    logging.getLogger(record["name"]).log(
        logging.getLevelName(record["level"].name), record["message"]
    )

logger.remove()                   # only your own handlers; settfex adds none
logger.add(_sink)
logger.enable("settfex")          # AFTER `import settfex` — see the note above
```

## Known issues

- **A flagged SEC company match can still be the wrong company.** `is_primary` means the SEC site
  recognised your query as *its own* identifier — SEC abbreviations and SET tickers are separate
  namespaces and they collide. `PMC` resolves, flagged, to `PORT AND MARINE CORPORATION` rather
  than the SET-listed `PMC LABEL MATERIAL`. Verify by comparing `company_name` against the issuer
  you intended; re-resolving and comparing `unique_id` proves only that resolution is
  deterministic. A caller-side check is proposed for 0.25.0.
- **`get_holidays()` fails intermittently, upstream** — the SET holiday endpoint sometimes
  answers HTTP 401 for the current year (the only year it serves), which no settfex version can
  fix. From 2026-09-20 this was reported as a persistent outage
  ([#140](https://github.com/lumduan/settfex/issues/140)), but a downstream poller running every
  30 minutes succeeded at least once on every logged day (32 dates). Over a measured 72 h
  (2026-11-04 → 11-07) about 9% of single calls succeeded, at least twice a day. Since
  0.24.1 a 401 fails immediately rather than retrying for ~128 s: try again later, and keep a
  fallback for market closures.

## Versioning policy

- **1.0 (from 1.0.0):** breaking changes require a major bump, and every public entry point passes
  the fault-injection contract (no silent data loss).
- **Coming from 0.x?** 1.0.0 removed only the ThaiBMA service (its website now forbids automated
  access) and `StaleDataError`, and added the Bank of Thailand API. If you still import
  `settfex.services.thaibma`, pin `settfex<1.0`.
- **0.x (until 0.30.1):** a minor bump could break.
- **From 0.24 on:** a `DeprecationWarning` one minor release before any removal or behaviour change.
- **Stored results from before 0.24.0?** Earlier versions could return incomplete data, or for a
  name lookup another company's data, without an error. Check them against the
  [data completeness advisory](https://github.com/lumduan/settfex/blob/v0.24.0/CHANGELOG.md#data-completeness-advisory).

## 📓 Interactive Examples

**New to settfex? Start here!** We have comprehensive Jupyter notebook examples that teach you everything step-by-step:

### 🎓 Learning Path

**Beginners :** Start with these three notebooks to get comfortable:
- [Stock List](https://github.com/lumduan/settfex/blob/main/examples/set/01_stock_list.ipynb) - Discover all Thai stocks
- [Highlight Data](https://github.com/lumduan/settfex/blob/main/examples/set/02_highlight_data.ipynb) - Get key metrics like P/E, market cap, dividends
- [Corporate Actions](https://github.com/lumduan/settfex/blob/main/examples/set/05_corporate_action.ipynb) - Track dividends and shareholder meetings

**Fundamental Analysis :** Build a complete stock analysis workflow:
- [Stock List](https://github.com/lumduan/settfex/blob/main/examples/set/01_stock_list.ipynb) → [Highlight Data](https://github.com/lumduan/settfex/blob/main/examples/set/02_highlight_data.ipynb) → [Price Performance](https://github.com/lumduan/settfex/blob/main/examples/set/10_price_performance.ipynb) → [Financial Statements](https://github.com/lumduan/settfex/blob/main/examples/set/11_financial.ipynb)

**Professional Trading :** Master all features for institutional use:
- All 20 SET notebooks + TFEX notebooks (see below)

### 📊 SET Examples (Stock Exchange of Thailand)

All examples include beginner explanations, professional trading use cases, and data export examples:

1. **[Stock List](https://github.com/lumduan/settfex/blob/main/examples/set/01_stock_list.ipynb)** - Fetch and filter all stocks, build portfolio universes
2. **[Highlight Data](https://github.com/lumduan/settfex/blob/main/examples/set/02_highlight_data.ipynb)** - Value screeners, dividend portfolios, risk-adjusted returns
3. **[Stock Profile](https://github.com/lumduan/settfex/blob/main/examples/set/03_stock_profile.ipynb)** - Listing details, IPO data, foreign ownership
4. **[Company Profile](https://github.com/lumduan/settfex/blob/main/examples/set/04_company_profile.ipynb)** - ESG ratings, governance scores, management
5. **[Corporate Actions](https://github.com/lumduan/settfex/blob/main/examples/set/05_corporate_action.ipynb)** - Dividend calendars, shareholder meetings
6. **[Shareholder Data](https://github.com/lumduan/settfex/blob/main/examples/set/06_shareholder.ipynb)** - Ownership analysis, free float monitoring
7. **[NVDR Holders](https://github.com/lumduan/settfex/blob/main/examples/set/07_nvdr_holder.ipynb)** - NVDR ownership tracking and analysis
8. **[Board of Directors](https://github.com/lumduan/settfex/blob/main/examples/set/08_board_of_director.ipynb)** - Board composition and management structure
9. **[Trading Statistics](https://github.com/lumduan/settfex/blob/main/examples/set/09_trading_statistics.ipynb)** - Multi-period performance and volatility
10. **[Price Performance](https://github.com/lumduan/settfex/blob/main/examples/set/10_price_performance.ipynb)** - Sector comparison and alpha calculation
11. **[Financial Statements](https://github.com/lumduan/settfex/blob/main/examples/set/11_financial.ipynb)** - Balance sheet, income, cash flow analysis
12. **[Earnings Call (Opportunity Day)](https://github.com/lumduan/settfex/blob/main/examples/set/12_earnings_call.ipynb)** - OPPDAY calendar, YouTube links, Thai transcripts for AI
13. **[Chart Quotation & Latest Price](https://github.com/lumduan/settfex/blob/main/examples/set/13_chart_quotation.ipynb)** - Intraday series and the latest traded price relative to now
14. **[Latest Historical Trading](https://github.com/lumduan/settfex/blob/main/examples/set/14_latest_historical_trading.ipynb)** - Latest trading-day summary: OHLCV, P/E, P/BV, market cap
15. **[Market Index](https://github.com/lumduan/settfex/blob/main/examples/set/15_market_index.ipynb)** - Index directory, SET50/SETESG quotations, constituents, and index membership per stock
16. **[SET News](https://github.com/lumduan/settfex/blob/main/examples/set/16_news.ipynb)** - Company news/disclosures for all stocks: symbol/date/keyword filters, Thai headlines
17. **[Market Holidays](https://github.com/lumduan/settfex/blob/main/examples/set/17_holiday.ipynb)** - Official market-closure calendar: is the market open, next holiday, long weekends
18. **[Asset Types & Depositary Receipts](https://github.com/lumduan/settfex/blob/main/examples/set/18_dr_and_asset_type.ipynb)** - Tell stocks/ETFs/DRs/DWs apart, DR profiles, and DR prices from SET
19. **[Analyst Consensus (IAA)](https://github.com/lumduan/settfex/blob/main/examples/set/19_analyst_consensus.ipynb)** - Broker target prices, forecasts, research PDF links, and a whole-market buy/hold/sell screener
20. **[Stock Info](https://github.com/lumduan/settfex/blob/main/examples/set/20_stock_info.ipynb)** - Live quote block and trading signs (SP/NC/NP/CB/XD): is a symbol suspended, best bid/offer, every security type

### 📈 TFEX Examples (Thailand Futures Exchange)

Professional derivatives trading workflows with margin calculations and risk management:

1. **[Series List](https://github.com/lumduan/settfex/blob/main/examples/tfex/01_series_list.ipynb)** - Discover futures/options, rollover monitoring, options chains
2. **[Trading Statistics](https://github.com/lumduan/settfex/blob/main/examples/tfex/02_trading_statistics.ipynb)** - Margin requirements, position sizing, P/L tracking
3. **[Underlying Price](https://github.com/lumduan/settfex/blob/main/examples/tfex/03_underlying_price.ipynb)** - Underlying instrument prices for TFEX series (SET50 spot for index futures/options)

**[📂 View All Examples](https://github.com/lumduan/settfex/tree/main/examples/)** - Complete index with learning guides

## 📚 Full Documentation

**Building an AI agent or LLM tool?** Start with **[AGENTS.md](https://github.com/lumduan/settfex/blob/main/AGENTS.md)** — the service map,
the flat `get_*()` calling contract, and the failure modes that silently produce wrong answers.

Want to dig deeper? Check out our detailed guides:

### SET Services

- **[Stock List Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/list.md)** - Get all stocks on SET/mai
- **[Highlight Data Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/highlight_data.md)** - Market metrics and valuations
- **[Stock Profile Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/profile_stock.md)** - Listing details and share structure
- **[Company Profile Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/profile_company.md)** - Full company information
- **[Corporate Action Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/corporate_action.md)** - Dividends, meetings, and events
- **[Shareholder Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/shareholder.md)** - Major shareholders and ownership data
- **[NVDR Holder Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/nvdr_holder.md)** - NVDR holder information and ownership
- **[Board of Director Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/board_of_director.md)** - Board of directors and management structure
- **[Trading Statistics Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/trading_stat.md)** - Historical trading performance and metrics
- **[Price Performance Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/price_performance.md)** - Stock, sector, and market price performance comparison
- **[Financial Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/financial.md)** - Balance sheet, income statement, and cash flow data
- **[Chart Quotation Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/chart_quotation.md)** - Intraday/historical price chart series, plus the latest *traded* price relative to now (DRs included, since 2.0.0)
- **[Latest Historical Trading Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/latest_historical_trading.md)** - Latest trading day summary with OHLCV and valuation metrics
- **[Earnings Call (Opportunity Day) Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/earnings_call.md)** - OPPDAY earnings-call calendar with YouTube links, as models or a DataFrame
- **[Market Index Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/index.md)** - Index directory (SET50/SET100/sSET/SETESG/...), quotations, constituents, and latest index value
- **[News Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/news.md)** - Company news and disclosures for all stocks, with symbol/date/keyword filters
- **[Market Holiday Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/holiday.md)** - Official SET market-closure calendar for the year, in English or Thai
- **[DR Profile Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/profile_dr.md)** - Depositary Receipt details: issuer, underlying, conversion ratio
- **[Analyst Consensus Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/analyst_consensus.md)** - IAA broker target prices, earnings forecasts and research PDF links, plus a market-wide buy/hold/sell screener
- **[Stock Info Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/info.md)** - Live quote block and trading signs (`SP`/`NC`/`NP`/`CB`/`XD`) for every security type, plus best bid/offer

### TFEX Services

- **[TFEX Series List Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/tfex/list.md)** - Get all futures and options series on TFEX
- **[TFEX Trading Statistics Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/tfex/trading_statistics.md)** - Trading statistics, settlement prices, and margin requirements

### SEC Services (market.sec.or.th)

- **[SEC Document Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/sec/financial_report.md)** - List and download the raw disclosure documents filed with the Thai SEC (the original financial-statement Excel package, Form 56-1, Form 56-2, Key Financial Ratio, MD&A)
- **[SEC Form 59: Executive Trades](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/sec/executive_trades.md)** - Directors' and executives' reported trades (แบบ 59), with the report behind each row: holdings before and after, unrounded price, channel and counterparty. Marks spouse duplicates and revoked filings instead of counting them

### Bank of Thailand Services (gateway.api.bot.or.th): needs your own free token

- **[Bank of Thailand API](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/bot/bank_of_thailand.md)** - The policy rate, BIBOR, deposit/loan and interbank rates, any BOT statistics series (THOR, government yields...), THB exchange rates, debt securities auctions, financial institutions' holidays, and the BOT licence register. 6 products, 32 endpoints, 1.0.0

### Utilities

- **[AsyncDataFetcher](https://github.com/lumduan/settfex/blob/main/docs/settfex/utils/data_fetcher.md)** - Low-level async HTTP client
- **[Session Caching](https://github.com/lumduan/settfex/blob/main/docs/settfex/utils/session_caching.md)** - How we make things 25x faster

## 🎯 What Can You Do?

### SET (Stock Exchange of Thailand)

#### 📋 Get Stock List

Want to see all stocks trading on SET? Easy!

```python
from settfex.services.set import get_stock_list

stock_list = await get_stock_list()
print(f"Found {stock_list.count} stocks!")

# Filter by market
set_stocks = stock_list.filter_by_market("SET")
mai_stocks = stock_list.filter_by_market("mai")

# Index memberships are included by default
print(stock_list.get_symbol("CPALL").indices)   # ['SET50', 'SET100', 'SETESG', ...]
set50_members = stock_list.filter_by_index("SET50")

# Filter by asset type (stock, ETF, DR, DW, warrant, ...)
drs = stock_list.filter_by_asset_type("dr")     # GOOG80, MICRON01, ...
etfs = stock_list.filter_by_asset_type("etf")
```

**👉 [Learn more about Stock Lists](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/list.md)**

---

#### 📈 Get Market Index Data

Track SET50, SET100, sSET, SETESG, and every other index — quotes and constituents!

```python
from settfex import SetIndex
from settfex.services.set import get_index_list, get_index_info_list

# All indices with one call each
indices = await get_index_list()                 # directory: 55 indices
quotes = await get_index_info_list()             # live quotes for the 11 headline indices

# Deep-dive one index
index = SetIndex("SET50")
info = await index.get_info()                    # last, change, OHLC, volume, value, status
print(f"SET50: {info.last} ({info.percent_change:+.2f}%) [{info.market_status}]")

constituents = await index.get_constituents()    # 50 stocks with full quote rows
latest = await index.get_latest_price()          # latest traded index value (intraday)
```

**👉 [Learn more about Market Indices](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/index.md)**

---

#### 💰 Get Stock Highlight Data

Need market cap, P/E ratio, dividend yield? We got you!

```python
from settfex.services.set import Stock

stock = Stock("CPALL")
data = await stock.get_highlight_data()

print(f"Market Cap: {data.market_cap:,.0f} THB")
print(f"P/E Ratio: {data.pe_ratio}")
print(f"Dividend Yield: {data.dividend_yield}%")
```

**👉 [Learn more about Highlight Data](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/highlight_data.md)**

---

#### 📊 Get Stock Profile

Want to know when a company was listed? Its IPO price? Foreign ownership limits?

```python
from settfex.services.set import get_profile

profile = await get_profile("PTT")

print(f"Listed: {profile.listed_date}")
print(f"IPO Price: {profile.ipo} {profile.currency}")
print(f"Foreign Limit: {profile.percent_foreign_limit}%")
```

**👉 [Learn more about Stock Profiles](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/profile_stock.md)**

---

#### 🏢 Get Company Profile

Curious about company details, management, auditors, or ESG ratings?

```python
from settfex.services.set import get_company_profile

company = await get_company_profile("CPN")

print(f"Company: {company.name}")
print(f"Website: {company.url}")
print(f"CG Score: {company.cg_score}/5")
print(f"ESG Rating: {company.setesg_rating}")
print(f"Executives: {len(company.managements)}")
```

**👉 [Learn more about Company Profiles](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/profile_company.md)**

---

#### 📅 Get Corporate Actions

Track dividends, shareholder meetings, and other corporate events:

```python
from settfex.services.set import get_corporate_actions

actions = await get_corporate_actions("AOT")

for action in actions:
    if action.ca_type == "XD":
        print(f"Dividend: {action.dividend} {action.currency}")
        print(f"XD Date: {action.x_date}")
        print(f"Payment Date: {action.payment_date}")
    elif action.ca_type == "XM":
        print(f"Meeting: {action.meeting_type}")
        print(f"Agenda: {action.agenda}")
```

**👉 [Learn more about Corporate Actions](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/corporate_action.md)**

---

#### 👥 Get Shareholder Data

See who owns what! Get major shareholders, free float, and ownership distribution:

```python
from settfex.services.set import get_shareholder_data

data = await get_shareholder_data("MINT")

print(f"Total Shareholders: {data.total_shareholder:,}")
print(f"Free Float: {data.free_float.percent_free_float:.2f}%")

for sh in data.major_shareholders[:5]:
    print(f"{sh.sequence}. {sh.name}: {sh.percent_of_share:.2f}%")
```

**👉 [Learn more about Shareholder Data](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/shareholder.md)**

---

#### 📜 Get NVDR Holder Data

Track Non-Voting Depository Receipt (NVDR) holders and their ownership:

```python
from settfex.services.set import get_nvdr_holder_data

data = await get_nvdr_holder_data("MINT")

print(f"Symbol: {data.symbol}")  # MINT-R
print(f"Total NVDR Holders: {data.total_shareholder:,}")

for holder in data.major_shareholders[:5]:
    print(f"{holder.sequence}. {holder.name}: {holder.percent_of_share:.2f}%")
```

**👉 [Learn more about NVDR Holder Data](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/nvdr_holder.md)**

---

#### 👔 Get Board of Directors

See who's running the show! Get board of directors and management information:

```python
from settfex.services.set import get_board_of_directors

directors = await get_board_of_directors("MINT")

for director in directors:
    positions = ", ".join(director.positions)
    print(f"{director.name}: {positions}")

# Find the Chairman
chairman = next((d for d in directors if "CHAIRMAN" in d.positions), None)
if chairman:
    print(f"Chairman: {chairman.name}")
```

**👉 [Learn more about Board of Directors](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/board_of_director.md)**

---

#### 📊 Get Trading Statistics

Track historical trading performance with comprehensive statistics across multiple time periods:

```python
from settfex.services.set import get_trading_stats

stats = await get_trading_stats("MINT")

# YTD performance
ytd = next(s for s in stats if s.period == "YTD")
print(f"YTD Performance: {ytd.percent_change:.2f}%")
print(f"Current Price: {ytd.close:.2f} THB")
print(f"P/E Ratio: {ytd.pe}, Market Cap: {ytd.market_cap:,.0f} THB")

# Compare different periods
for stat in stats:
    print(f"{stat.period}: {stat.close:.2f} THB ({stat.percent_change:+.2f}%)")
```

**👉 [Learn more about Trading Statistics](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/trading_stat.md)**

---

#### 📈 Get Price Performance

Compare stock performance against sector and market with comprehensive price change data:

```python
from settfex.services.set import get_price_performance

data = await get_price_performance("MINT")

# Stock performance
print(f"Stock: {data.stock.symbol}")
print(f"  YTD: {data.stock.ytd_percent_change:+.2f}%")
print(f"  P/E: {data.stock.pe_ratio}, P/B: {data.stock.pb_ratio}")

# Sector comparison
print(f"Sector ({data.sector.symbol}): {data.sector.ytd_percent_change:+.2f}%")

# Market comparison
print(f"Market ({data.market.symbol}): {data.market.ytd_percent_change:+.2f}%")
```

**👉 [Learn more about Price Performance](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/price_performance.md)**

---

#### 📉 Get Chart Quotation & Latest Traded Price

Fetch the intraday/historical price series for any stock, or jump straight to the latest *traded* price relative to now (null future/lunch/no-trade buckets are excluded automatically):

```python
from settfex.services.set import get_chart_quotation, get_latest_price

# The latest TRADED quotation right now (or None if nothing has traded yet)
quote = await get_latest_price("CPALL")
if quote:
    print(f"{quote.local_datetime}: {quote.price} (vol {quote.volume:,.0f})")

# Or work with the full series — intraday (1-minute) or historical (daily)
chart = await get_chart_quotation("CPALL", period="1D")
print(f"Prior close: {chart.prior}, data points: {len(chart.quotations)}")
print(f"Latest price (with prior fallback): {chart.get_latest_price()}")

chart_1y = await get_chart_quotation("CPALL", period="1Y")
print(f"1Y data points: {len(chart_1y.quotations)}")
```

> **Every symbol, DRs included, is priced from SET.** `Stock("GOOG80").get_latest_price()` is
> the DR's own traded price on SET, exactly like a stock (since 2.0.0; see the next section).

**👉 [Learn more about Chart Quotation & Latest Price](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/chart_quotation.md)**

---

#### 🌏 Get Asset Types & Depositary Receipt Prices

SET lists more than common stocks — ETFs, DRs, DWs, warrants, preferred shares and unit trusts all
share the same APIs. Find out what a symbol actually *is*, and read a DR's terms and price from SET:

```python
from settfex.services.set import AssetType, Stock

# What kind of instrument is this?
await Stock("CPALL").get_asset_type()      # AssetType.STOCK              ('stock')
await Stock("1DIV").get_asset_type()       # AssetType.ETF                ('etf')
await Stock("GOOG80").get_asset_type()     # AssetType.DEPOSITARY_RECEIPT ('dr')

# DRs: issuer, underlying and conversion ratio, as SET publishes them
dr = Stock("GOOG80")
profile = await dr.get_dr_profile()
print(profile.underlying, profile.underlying_exchange, profile.conversion_ratio)  # GOOG ... "2,000 : 1"

# A DR's price is its own traded price on SET, like any stock
quote = await dr.get_latest_price()        # Quotation: price, volume, value, change
info = await dr.get_info()                 # live quote block: last, prior, OHLC, best bid/offer
```

> **Since 2.0.0 settfex computes no DR "indicative" (fair-value) price.** SET publishes none: its
> DR page links out to a third-party chart for that, and settfex no longer contacts that party.
> `get_dr_indicative_price()`, `Stock.get_indicative_price()` and the indicative-link helpers
> were removed (see the [CHANGELOG](https://github.com/lumduan/settfex/blob/v2.0.0/CHANGELOG.md)).

**👉 [Learn more about DR Profiles](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/profile_dr.md)**

---

#### 🚦 Check Trading Signs (is it suspended?)

The quote block is the only source of a symbol's trading `sign` — and the only one that has it
for warrants, DWs and DRs too. SET packs every active sign into **one comma-separated string**,
so never compare `sign == "SP"`:

```python
from settfex.services.set import Stock, get_stock_info

info = await get_stock_info("GRAND")
print(info.sign)            # 'SP, CB, CS, CC'  <- several codes in one string
print(info.signs)           # ['SP', 'CB', 'CS', 'CC']
print(info.is_suspended)    # True
print(info.has_sign("nc"))  # False (case-insensitive)

# Live quote data comes with it
print(f"{info.name_en}: last={info.last} bid/ask={info.best_bid}/{info.best_offer}")
print(f"status={info.market_status} as of {info.market_date_time}")

# Or through the Stock facade
halted = await Stock("INGRS").is_suspended()
```

> ⚠️ `market_status` reads `'Closed'` for **every** symbol outside trading hours — it is not a
> suspension flag. Only `is_suspended` (which reads the per-symbol sign) answers that.
> A halted symbol returns HTTP 200 with `last`/OHLC/volume `None` and an empty book; use `prior`.

**👉 [Learn more about Stock Info](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/info.md)**

---

#### 🎯 Get Analyst Consensus

Broker target prices, earnings forecasts and links to each broker's research PDF — split into the
two tables the Settrade page shows (aggregates, and one row per broker):

```python
from settfex.services.set import get_analyst_consensus, get_consensus_overall

data = await get_analyst_consensus("GULF")
print(f"{data.count} brokers | target {data.low.target_price}–{data.high.target_price} "
      f"(median {data.median.target_price})")

for broker, url in data.research_urls:      # brokers that published a PDF
    print(f"{broker:<10} {url}")

# Two DataFrames (needs the optional `dataframe` extra)
stats_df = data.stats_to_dataframe()        # average / median / high / low
brokers_df = data.to_dataframe()            # broker, analyst, recommend, target, PDF link

# Buy/hold/sell counts — omit the symbol for a whole-market screener
summary = await get_consensus_overall("GULF")
row = summary.get("GULF")
print(f"{row.buy} buy / {row.hold} hold / {row.sell} sell ({row.bullish}% bullish)")

market = await get_consensus_overall()      # every covered SET stock, one request
```

**👉 [Learn more about Analyst Consensus](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/analyst_consensus.md)**

---

#### 💰 Get Financial Statements

Fetch comprehensive financial data including balance sheet, income statement, and cash flow:

```python
from settfex.services.set import (
    get_balance_sheet,
    get_income_statement,
    get_cash_flow
)

# Balance sheet
balance_sheets = await get_balance_sheet("CPALL")
latest = balance_sheets[0]
print(f"Period: {latest.quarter} {latest.year}")
print(f"Total Assets: {latest.accounts[0].amount:,.0f}K")

# Income statement
income_statements = await get_income_statement("CPALL")
for stmt in income_statements[:3]:
    print(f"{stmt.quarter} {stmt.year}: {stmt.status}")

# Cash flow
cash_flows = await get_cash_flow("CPALL")
```

**👉 [Learn more about Financial Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/financial.md)**

---

#### 📊 Get Latest Historical Trading

Get the latest trading day summary with OHLCV, P/E, P/BV, dividend yield, and market cap:

```python
from settfex.services.set import get_latest_historical_trading

trading = await get_latest_historical_trading("CPALL")

print(f"Date: {trading.date}")
print(f"Close: {trading.close:.2f} THB ({trading.percent_change:+.2f}%)")
print(f"P/E: {trading.pe}, P/BV: {trading.pbv}")
print(f"Market Cap: {trading.market_cap:,.0f} THB")
```

**👉 [Learn more about Latest Historical Trading](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/latest_historical_trading.md)**

---

#### 🎤 Get Earnings Call (Opportunity Day) Calendar

Fetch the SET Opportunity Day earnings-call calendar — symbol, company, date, clip duration,
and a ready-to-use YouTube link — as typed models or a pandas DataFrame:

```python
from settfex.services.set import get_earnings_calls, get_earnings_calls_dataframe

# Typed models
response = await get_earnings_calls()
for item in response.items[:5]:
    print(item.symbol, item.company_name_clean, item.youtube_url)

# …or straight to a DataFrame (requires: pip install "settfex[dataframe] @ git+ssh://git@github.com/lumduan/settfex.git")
df = await get_earnings_calls_dataframe()
# columns: stock_name, company_name, earnings_call_date, video_clip_time, youtube_url

# Search one company, or filter by quarter/type
hann = await get_earnings_calls(keyword="HANN")

# Grab the WHOLE archive fast — pages are fetched concurrently, with an optional progress bar
# (pip install "settfex[progress] @ git+ssh://git@github.com/lumduan/settfex.git"):
from settfex.services.set import get_all_earnings_calls
everything = await get_all_earnings_calls(progress=True)   # ~9520 records in ~15s (~10x faster)

# Thai subtitles as raw text for AI/LLM use (pip install "settfex[transcript] @ git+ssh://git@github.com/lumduan/settfex.git"):
from settfex.services.set import fetch_transcripts, get_earnings_call_transcript
await fetch_transcripts(hann.items)               # fills item.transcript (Thai) per video
text = await get_earnings_call_transcript(6319)   # …or one presentation's transcript by id
```

> ⚠️ **Transcripts & YouTube limits.** YouTube rate-limits / IP-blocks aggressively (especially
> from cloud servers), so transcript fetching is built for a **filtered** set (a company /
> quarter) — not the full ~9,520-video archive — and defaults to low concurrency (3). A
> blocked/missing/disabled transcript simply comes back as `None`; if your host IP is blocked,
> pass `proxies={"http": ..., "https": ...}`. Results can vary by IP.

**👉 [Learn more about the Earnings Call Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/earnings_call.md)**

---

#### 📰 Get SET News & Disclosures (All Stocks)

Company news for the whole market in one call — or filtered by symbol, date window, and keyword:

```python
from settfex.services.set import get_news

# Latest trading day, ALL stocks (company disclosures, English)
news = await get_news()
print(f"{news.count} items")

# One stock, Thai headlines, a July window
# (dates are dd/MM/yyyy or datetime.date objects — ISO strings raise InvalidDateError)
cpall = await get_news(symbol="CPALL", lang="th", from_date="01/07/2026", to_date="17/07/2026")

# Helpers: today's items, financial statements only
today = news.filter_today()
fin = news.filter_by_tag("financial-statement")

# An item's attachment (0.30.0): the statement zip on weblink.set.or.th
from settfex.services.set import get_news_detail
detail = await get_news_detail(cpall.filter_by_tag("financial-statement")[0])
print(detail.download_url, detail.file_path)
```

**👉 [Learn more about the News Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/news.md)**

---

#### 📅 Check Market Holidays

The official SET market-closure calendar for the year, in English or Thai:

```python
from datetime import date
from settfex.services.set import get_holidays

# Defaults to the current year in Asia/Bangkok
calendar = await get_holidays()
print(f"{calendar.count} holidays in {calendar.year}")

for holiday in calendar.holidays[:3]:
    print(f"{holiday.holiday_date:%Y-%m-%d %a}  {holiday.description}")
# 2026-01-01 Thu  New Year's Day
# 2026-01-02 Fri  Additional special holiday
# 2026-03-03 Tue  Makha Bucha Day

calendar.is_holiday(date(2026, 1, 1))   # True
calendar.next_holiday()                 # the next closure from today
calendar.filter_by_month(4)             # Songkran cluster

# Thai names
thai = await get_holidays(lang="th")
```

> ⚠️ Two limits worth knowing: the API serves **only the current year**, and `is_holiday()` means
> *"on SET's published holiday list"* — **weekends are not in the payload**, so combine it with a
> weekday check to answer "is the market open?".

**👉 [Learn more about the Market Holiday Service](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/set/holiday.md)**

---

### TFEX (Thailand Futures Exchange)

#### 📋 Get TFEX Series List

Want to see all futures and options trading on TFEX? Easy!

```python
from settfex.services.tfex import get_series_list

series_list = await get_series_list()
print(f"Found {series_list.count} series!")

# Filter active futures only
active_futures = [s for s in series_list.get_futures() if s.active]
print(f"Active futures: {len(active_futures)}")

# Filter by underlying
set50_series = series_list.filter_by_underlying("SET50")
print(f"SET50 contracts: {len(set50_series)}")
```

**👉 [Learn more about TFEX Series List](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/tfex/list.md)**

---

#### 📊 Get TFEX Trading Statistics

Get comprehensive trading statistics including settlement prices, margin requirements, and days to maturity!

```python
from settfex.services.tfex import get_trading_statistics

stats = await get_trading_statistics("S50Z25")

print(f"Settlement Price: {stats.settlement_price:.5f}")
print(f"Days to Maturity: {stats.day_to_maturity}")
print(f"Initial Margin: {stats.im:,.2f} THB")
print(f"Maintenance Margin: {stats.mm:,.2f} THB")

# Calculate margin coverage
capital = 500000
max_contracts = int(capital / stats.im)
print(f"Can trade {max_contracts} contracts with {capital:,.0f} THB")
```

**👉 [Learn more about TFEX Trading Statistics](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/tfex/trading_statistics.md)**

---

### Bank of Thailand (BOT API)

New in 1.0.0. It replaces the ThaiBMA service, which was removed because `www.thaibma.or.th` now
forbids automated access.

#### 🔑 Get your tokens (free, a few minutes)

The Bank of Thailand gives each user their own tokens; settfex only connects. Full guide:
**https://portal.api.bot.or.th/manual**

1. Go to https://portal.api.bot.or.th, click **Log in**, then **Sign up Now**. Register with your
   email (a code is sent to it), a password and your name.
2. Open **[Catalogues](https://portal.api.bot.or.th/portal/catalogue-products)**, pick a product,
   choose its plan and click **Access with this plan**.
3. Click the cart icon, **create an application** (any name), and submit it for approval.
4. Once approved, open the app's page and **copy each credential's *Token*** (not *Token Hash*).

**Each token works for ONE product.** Subscribe the app to every product you want; each gets its
own credential.

#### 🗝️ Give settfex the tokens

Put them in a `.env` file in your working directory (copy
[`.env.example`](https://github.com/lumduan/settfex/blob/main/.env.example)), or in the environment:

```bash
BANK_OF_THAILAND_TOKEN_INTEREST_RATES=...
BANK_OF_THAILAND_TOKEN_STATISTICS=...
BANK_OF_THAILAND_TOKEN_EXCHANGE_RATES=...
BANK_OF_THAILAND_TOKEN_DEBT_SECURITIES_AUCTION=...
BANK_OF_THAILAND_TOKEN_OTHERS=...           # financial institutions' holidays
BANK_OF_THAILAND_TOKEN_LICENSE_CHECK=...
# BANK_OF_THAILAND_TOKEN=...                # fallback for any product without its own key
```

Or pass one in code, e.g. `await get_policy_rate(token="...")`. settfex never logs a token.

#### 🏦 Use it

```python
from settfex.services.bot import (
    KNOWN_SERIES, get_bibor, get_exchange_rates, get_policy_rate, get_stat_observations,
)

rate = await get_policy_rate()
print(rate.rate, rate.announcement_date)                  # 1.0 2026-10-28

bibor = await get_bibor("2026-11-16", "2026-11-20")       # the average fixing, O/N .. 1Y
print(bibor.rows[0].three_months, bibor.rows[0].six_months)

thor = await get_stat_observations(KNOWN_SERIES["thor_average_3m"], "2026-11-01")
print(thor.latest)                                        # period='2026-11-23' value=0.99566

usd = await get_exchange_rates("monthly", "2026-08", "2026-10", currency="USD")
print([(r.period, r.mid_rate) for r in usd.rows])
```

Every BOT value arrives as text. settfex returns numbers, and `None` where BOT sent nothing. Some
BOT tables answer with empty rows: check `report.has_values`.

**👉 [Learn more about the Bank of Thailand API](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/bot/bank_of_thailand.md)**

---

### SEC (Thai Securities and Exchange Commission)

#### 🧾 Directors' and executives' trades (Form 59)

Every reported insider trade, with the report behind it: holdings before and after, the exact
average price, the trading channel, the counterparty.

```python
from settfex.services.sec import get_executive_trades

trades = await get_executive_trades(symbol="SPALI", date_type="transaction",
                                    start="2026-09-01", end="2026-09-30", with_details=True)
for t in trades.economic_trades():       # copies and revoked filings removed
    print(t.transaction_date, t.reporter_name, "->", t.executor_name or "(self)",
          t.side, f"{t.quantity:,}", t.detail.avg_price if t.detail else t.price)
print(trades.economic_trades().to_table())   # the Thai summary table
```

The named executive is the person who **filed**, who may not be the one who traded (a spouse, a
child, a family company). When both spouses are executives, one trade is listed twice. Count
trades on `economic_trades()`, never on the raw list.

**👉 [Learn more about SEC Form 59](https://github.com/lumduan/settfex/blob/main/docs/settfex/services/sec/executive_trades.md)**

---

## 🚀 Why settfex?

### ⚡ Blazing Fast

First request takes ~2 seconds (warming up). After that? **100ms!** That's 25x faster thanks to smart session caching.

**Dual-Site Support**: Separate cached sessions for SET and TFEX - each optimized for its own API!

**👉 [Learn about Session Caching](https://github.com/lumduan/settfex/blob/main/docs/settfex/utils/session_caching.md)**

### 🇹🇭 Thai Language Support

Full UTF-8 support for Thai characters. Company names, sectors, everything just works!

### 🔒 Type Safe

Everything is type-hinted and validated with Pydantic. Your IDE will love it!

### 🪵 Smart Logging

Beautiful logs with loguru. Debug issues easily or turn them off in production.

## 💡 Quick Example

Here's everything in action:

```python
import asyncio
from settfex.services.set import (
    get_stock_list,
    get_profile,
    get_company_profile,
    get_corporate_actions,
    get_board_of_directors,
    get_trading_stats,
    Stock
)

async def analyze_stock(symbol: str):
    # Get basic info from stock list
    stock_list = await get_stock_list()
    stock_info = stock_list.get_symbol(symbol)

    if not stock_info:
        print(f"Stock {symbol} not found!")
        return

    print(f"📊 {stock_info.name_en} ({symbol})")
    print(f"Market: {stock_info.market}")
    print(f"Sector: {stock_info.sector}")

    # Get detailed metrics
    stock = Stock(symbol)
    highlight = await stock.get_highlight_data()

    print(f"\n💰 Valuation:")
    print(f"Market Cap: {highlight.market_cap:,.0f} THB")
    print(f"P/E Ratio: {highlight.pe_ratio}")
    print(f"Dividend Yield: {highlight.dividend_yield}%")

    # Get listing details
    profile = await get_profile(symbol)
    print(f"\n📅 Listed: {profile.listed_date}")
    print(f"IPO: {profile.ipo} {profile.currency}")

    # Get company info
    company = await get_company_profile(symbol)
    print(f"\n🏢 {company.name}")
    print(f"Website: {company.url}")
    print(f"ESG Rating: {company.setesg_rating}")

    # Get corporate actions
    actions = await get_corporate_actions(symbol)
    print(f"\n📅 Corporate Actions: {len(actions)}")
    for action in actions[:3]:  # Show first 3
        if action.ca_type == "XD":
            print(f"  Dividend: {action.dividend} {action.currency}")
        elif action.ca_type == "XM":
            print(f"  Meeting: {action.meeting_type}")

    # Get board of directors
    directors = await get_board_of_directors(symbol)
    print(f"\n👔 Board of Directors: {len(directors)}")
    chairman = next((d for d in directors if "CHAIRMAN" in d.positions), None)
    if chairman:
        print(f"  Chairman: {chairman.name}")

    # Get trading statistics
    stats = await get_trading_stats(symbol)
    ytd = next((s for s in stats if s.period == "YTD"), None)
    if ytd:
        print(f"\n📊 Trading Statistics (YTD):")
        print(f"  Performance: {ytd.percent_change:+.2f}%")
        print(f"  Volume: {ytd.total_volume:,.0f} shares")
        print(f"  Turnover: {ytd.turnover_ratio:.2f}%")

# Run it!
asyncio.run(analyze_stock("PTT"))
```

## 🛠️ Advanced Usage

Need more control? We've got you covered!

```python
from settfex.utils.data_fetcher import AsyncDataFetcher, FetcherConfig

# Custom configuration
config = FetcherConfig(
    timeout=60,           # Longer timeout
    max_retries=5,        # More retries
    browser_impersonate="safari17_0"  # Different browser
)

# Use with any service
from settfex.services.set.stock import StockHighlightDataService

service = StockHighlightDataService(config=config)
data = await service.fetch_highlight_data("CPALL")
```

**👉 [Learn more about AsyncDataFetcher](https://github.com/lumduan/settfex/blob/main/docs/settfex/utils/data_fetcher.md)**

## 🧪 Optional: Configure Logging

By default, settfex only shows ERROR-level logs to keep your terminal clean. Want to see more?

```python
from settfex.utils.logging import setup_logger

# Turn on detailed logs for debugging
setup_logger(level="DEBUG", log_file="logs/settfex.log")

# Or just INFO level for general monitoring
setup_logger(level="INFO")

# Now run your code - you'll see what's happening!
stock_list = await get_stock_list()
```

Great for debugging or monitoring in production. Default is ERROR level for clean output.

## 🧯 Error Handling

settfex raises typed exceptions from `settfex.exceptions` (all re-exported from the top level), so you can catch exactly what you need. They stay backward-compatible — fetch errors subclass `Exception`, validation errors subclass `ValueError`:

```python
from settfex import get_highlight_data
from settfex.exceptions import (
    FetchError,            # HTTP/transport failure — has .status_code and .symbol
    SymbolNotFoundError,   # HTTP 404 for a symbol — subclass of FetchError
    InvalidSymbolError,    # empty/invalid symbol  — subclass of ValueError
    InvalidLanguageError,  # unrecognized language — subclass of ValueError
)

try:
    data = await get_highlight_data("CPALLL")            # typo
except SymbolNotFoundError as exc:
    print(exc)              # "... HTTP 404 — did you mean 'CPALL'?"
    print(exc.suggestion)   # "CPALL" — a network-free hint from a stock list you already fetched
except FetchError as exc:
    print(f"Fetch failed (HTTP {exc.status_code}) for {exc.symbol}")
```

`SymbolNotFoundError.suggestion` is computed only from the stock list already fetched this session (via `get_stock_list()`); a 404 never triggers an extra request, and it's `None` when no list has been fetched yet.

## 📋 Changelog

See **[CHANGELOG.md](https://github.com/lumduan/settfex/blob/main/CHANGELOG.md)** for the full, versioned release history (this project
follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) and
[Semantic Versioning](https://semver.org/)).

## 🤝 Contributing

We'd love your help making settfex better! Here's how:

1. Fork the repo
2. Create a feature branch: `git checkout -b feature/cool-new-thing`
3. Install dependencies: `uv sync`
4. Make your changes with proper type hints and tests
5. Run tests: `uv run pytest`
6. Run linting: `uv run ruff check .`
7. Type-check: `uv run mypy .`
8. Commit: `git commit -m 'Add cool new thing'`
9. Push: `git push origin feature/cool-new-thing`
10. Open a Pull Request

## 📜 License

MIT License - feel free to use this in your projects!

## ⚠️ Disclaimer

This library is not officially affiliated with the Stock Exchange of Thailand or Thailand Futures Exchange. Use at your own risk for educational and informational purposes.

## 🙋 Need Help?

- 📖 Check the [detailed documentation](https://github.com/lumduan/settfex/tree/main/docs/settfex/)
- 🐛 Found a bug? [Open an issue](https://github.com/lumduan/settfex/issues)

---

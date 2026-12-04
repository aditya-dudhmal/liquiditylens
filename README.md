# LiquidityLens

An educational US equity analytics terminal for comparing price-action patterns, auditing market data, and studying how simple strategies behave under explicit execution assumptions. The public-demo configuration uses deterministic fictional prices for 30 tickers. It does not provide investment advice, exchange order-book data, or real order execution.

## Run it

**Python 3.12+ and Node 24+**. No API key required.

```sh
python -m venv .venv
source .venv/bin/activate              # PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build
python -m uvicorn --app-dir backend liquiditylens.main:app
```

Open **http://127.0.0.1:8000** and **/docs** for the Swagger API. Keep Uvicorn bound to localhost when using privately licensed data. For frontend hot reload, run `npm --prefix frontend run dev` with the Python API also running. Or use `docker build -t liquiditylens .` and `docker run --rm -p 8000:10000 liquiditylens`.

## What to try

1. In **Scanner**, filter 30 tickers by sector, pattern, timeframe or score. Select NVDA to see candles, volume and price zones.
2. Inspect a pattern's explanation and inputs. The 0–100 scale measures rule alignment, not the probability of profitability.
3. In **Analytics**, compare the monitored sectors, inspect aligned-return correlations and data-quality metrics, or download the CSV report.
4. Run a **Backtesting Lab** simulation. Compare the equity curve with buy-and-hold and inspect the chronological holdout. Defaults are illustrative, not optimized.
5. In **Paper portfolio**, advance the synthetic clock, simulate a buy or sell, then add a note in the **Trading journal**. No account at a brokerage is needed.

## Implementation

- **React + TypeScript + Vite** terminal, Lightweight Charts candlesticks, and Recharts views.
- **Python + FastAPI** API, causal OHLCV pattern engine, deterministic explanations and event-based simulation.
- **SQLite** analyzed through CTEs, joins, window calculations and constraints. The market snapshot and paper-account storage are separate; see [schema and SQL](docs/database.md).
- **GitHub Actions** checks backend lint/test coverage, frontend tests and the production build. Docker packages both layers together.

See [architecture and API](docs/architecture.md), [quant methodology](docs/algorithms.md), [backtest assumptions](docs/backtest.md), and [interview and demo guide](docs/interview.md).

## Feeds and deployment

| Mode | Source and authorization |
| --- | --- |
| Synthetic | Default, credential-free. Values are fictional and reproducible, and timeframes are independently generated. |
| Historical replay | Local-only. Supply authorized OHLCV CSV files as described in the [database guide](docs/database.md). |
| Private live | Local-only, explicit opt-in plus authorized Alpaca credentials. IEX is one exchange, **not** consolidated US coverage. REST supplies completed candles; the separate live socket emits one-minute bars with reconnection. Live credentials and end-to-end vendor coverage were not tested. |

The public deployment guard is on by default. Do not turn it off on a public host and do not add credential variables there. See [Alpaca Basic limits](https://docs.alpaca.markets/us/docs/about-market-data-api) and [Render Free limits](https://render.com/docs/free). The checked-in Render blueprint requires the Free plan **and a workspace without a payment method** to honor a strict zero-spend requirement. With a card on file, Free can still accrue egress overages. Do not add a payment method, paid domain, disk or database for this deployment. A Free instance can sleep and lose local paper accounts; never use it as durable journal storage. The repo does not rely on paid AI APIs.

## Verification

```sh
ruff check backend tests
pytest --cov=liquiditylens --cov-report=term-missing
npm --prefix frontend test
npm --prefix frontend run build
```

No market efficacy or profitability is claimed. Known limits include fixed universe/survivorship bias, no point-in-time corporate membership or fundamental data, bar-level rather than exchange order-book inference, simplified execution and no portfolio-level cross-symbol strategy backtests. Future work: reproducible licensed historical datasets, corporate actions, schema migrations for durable storage, calibrated research with embargoed walk-forward splits, and more browser regression coverage.

**Development disclosure:** This is an AI-assisted portfolio project. Review, run and extend the code before describing personal contributions. Released under the [MIT License](LICENSE); third-party dependencies retain their licenses.

## Local preview

![LiquidityLens dashboard with synthetic candles](docs/overview.png)

[Verification log](docs/verification.md).

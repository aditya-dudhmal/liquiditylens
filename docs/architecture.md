# Architecture and API

```mermaid
flowchart LR
    User[React terminal] <-->|JSON and CSV| API[FastAPI]
    API <-->|labelled bars and closes| Provider[Data adapters]
    Provider --> Fixture[Synthetic fixture]
    Provider --> Replay[Authorized CSV replay]
    Provider --> IEX[Private Alpaca IEX]
    API --> Quant[Causal quantitative engine]
    Quant --> Simulator[Next-bar simulator]
    API --> SQL[SQLite report snapshots]
    API --> Paper[Anonymous virtual portfolio]
    Paper --> Ledger[(SQLite virtual ledger)]
```

The browser reads typed JSON and displays data-mode labels. On the public path, none of the requests require an external data connection. The backend computes reports and strategy outputs; the browser does not produce fictional performance results of its own. Candle and pattern objects are versioned implicitly by the API release; in future, version the API before changing their names or units.

## Entry points

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/api/health` | API version, available feed modes, tracked count, exchange schedule context |
| GET | `/api/scanner` | Universe snapshot with sortable rows, prices and indicators |
| GET | `/api/ticker/{symbol}` | Candles, indicators, signals, and optional score-weight overrides |
| GET | `/api/analytics` | SQL and aggregated metrics including coverage and sectors |
| GET | `/api/analytics.csv` | CSV export of volatility, trend and returns by symbol |
| POST | `/api/backtest` | Validated configuration; equity, benchmark, trade ledger and chronological evaluation |
| WS | `/api/stream` | Timestamped, labelled replay/fixture bars or private live 1-minute IEX bars |
| GET/POST | `/api/paper/account` | Start or retrieve an isolated synthetic simulation, using a bearer capability after creation |
| POST | `/api/paper/advance`, `/api/paper/order` | Move the fixture clock or simulate an order |
| PATCH | `/api/paper/journal/{order_id}` | Edit the note on one's own simulated fill |

REST snapshots accept `timeframe=1D|1H|15Min` and `mode=synthetic|replay|live`. Percentage values are numeric percentage points unless a field specifically says bps, and timestamp values carry their timezone. Indicator warm-up and insufficient analytics observations return null. Private data mode cannot be enabled through a browser request: the environment must explicitly allow it. Local IEX requests are bounded, rate-managed and cached briefly; a missing/rejected data provider is reported, not silently replaced by fake data.

## Engineering choices

- FastAPI serves the compiled frontend and API from the same origin. This avoids requiring cross-site credentials or browser CORS workarounds.
- Vite and typed chart interfaces keep the browser bundle independent of Python. No public market ticker credentials enter the browser.
- SQLite's standard-library driver and mostly portable SQL minimize deployment size. A PostgreSQL migration would need a new driver, parameter-style changes, dialect tests and explicit migrations; it is not currently supported at runtime.
- Quantitative routines use straightforward Python loops rather than Pandas/NumPy as dependencies. Explicit state at signal time is easier to audit; profiling should precede any vectorization that changes alignment semantics.
- A single service and ephemeral paper ledger make zero-cost hosting practical. No websocket reconnect loop exists on the frontend unless proactively consuming the streaming endpoint; the private upstream client itself reconnects.
- Private paper account bearer tokens are not URL parameters or credentials for actual assets. Do not put sensitive personal or investment notes into the disposable demo.

Production improvements would include authorization tied to actual accounts, global rate limits across replicas, durable migrations, and end-to-end provider and exchange-holiday tests with authorized data.

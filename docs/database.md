# Database and data provenance

```mermaid
erDiagram
  SECTORS ||--o{ SECURITIES : groups
  SECURITIES ||--o{ CANDLES : records
  SECTORS {
    text name PK
  }
  SECURITIES {
    text symbol PK
    text company
    text sector FK
  }
  CANDLES {
    text symbol PK,FK
    text timeframe PK
    text time PK
    real open
    real high
    real low
    real close
    integer volume
  }
```

The SQLite analytics snapshot stores normalized UTC OHLCV. The candle key combines symbol, timeframe and timestamp; a second index supports timestamp-first queries. This schema covers the analytical MVP, not simulated portfolio or journal persistence. `PRAGMA user_version = 1` records the baseline revision; add sequential migrations before using a long-lived database. Foreign keys and CHECK constraints guard sector membership, OHLC ordering, positive prices and nonnegative volume. Core SQL can move to PostgreSQL with parameter and migration tooling changes. SQLite snapshots currently use a fresh in-memory database for each analytics report rather than writing market data into a server-side cache.

## Data modes

- **Synthetic:** Credential-free and generated from deterministic, symbol/timeframe-keyed fixtures. Prices and volumes are fictional. The weekday-only clock is simplified and does not exclude exchange holidays. Different timeframes are independent fixture paths and are not resampled versions of the same market.
- **Replay:** Set `LIQUIDITYLENS_REPLAY_DIR` to an operator-controlled folder with files such as `AAPL_1D.csv`. Columns: `time,open,high,low,close,volume`. Timestamps must have offsets; duplicate timestamps and invalid OHLCV fail validation. Choose the source and make sure you have usage rights. Endpoint date labels, if any, reflect the supplied data, not today's market.
- **Private live:** Set `LIQUIDITYLENS_ENABLE_LIVE=1`, `APCA_API_KEY_ID` and `APCA_API_SECRET_KEY` only in a private deployment. The only market API hosts are Alpaca's read-only data and market-data stream endpoints, with IEX feed enforced. Never enable it in the public demo. Basic is IEX-only for real-time equities, not consolidated US market coverage; Alpaca documents 30 equity WebSocket symbols and 200 historical requests per minute. The local REST adapter budgets 190 requests per process per minute, retries transient failures and caches responses for 30 seconds. Optional minute-bar streaming requires `websockets>=14` and reconnects after transient failures. Feed authentication and coverage cannot be verified without authorized credentials. See [Alpaca Market Data API](https://docs.alpaca.markets/us/docs/about-market-data-api).

## SQL and report behavior

1. **Trend:** a CTE applies `LAG` to obtain the prior close and the prior timestamp per symbol. Simple return is `(current / prior - 1) × 100`. A framed `AVG` computes a moving average over up to 20 observations.
2. **Sector aggregation:** preliminary CTEs isolate the last two distinct universe timestamps and derive each comparable symbol's return. A left join retains sectors and counts available observations. Averaging gives equal weight to each covered symbol, not the sector index or entire market.
3. **Risk:** sample standard deviation of period returns times the square root of the assumed periods per year (252 daily, or 7 hourly / 26 quarter-hour observations per session). This assumes regular spacing and is a research statistic, not a risk forecast. For irregular replay feeds, verify spacing before interpreting it. Return summaries show mean/range; missing statistics return null, never an invented zero.
4. **Correlation:** Pearson correlation is computed from pairwise matching (prior and current) UTC timestamp intervals, with the observation count retained. Flat and undersampled series return null. A correct result therefore need not be a fully populated matrix.
5. **Quality:** input duplicates and malformed bars are counted and excluded; empty symbols remain visible. Coverage measures the monitored sample, not exchange uptime or data completeness.

## Market session context

`market_session(at=None)` evaluates the [published NYSE core session schedule](https://www.nyse.com/trade/hours-calendars) for 2026–2028 with Eastern time, daylight-saving transitions, scheduled holidays, and early closes. It returns unknown outside the verified years. It is schedule context, not an IEX feed freshness check, circuit-breaker monitor, or substitute for the provider's trading-status events.

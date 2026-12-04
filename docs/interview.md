# LiquidityLens: learning and interview guide

Use this guide with the source open. Explain a decision, point to the code, and show its test. The project was developed with AI assistance; distinguish what was generated, what you verified, and what you can independently change. Avoid implying that synthetic results describe actual securities, that this system trades, or that it is deployed unless you have verified the public URL.

## 30 questions and answers

| # | Question | Answer |
|---:|---|---|
| 1 | What problem does it solve? | It turns OHLCV candles into inspectable pattern events, SQL analytics and repeatable simulations rather than presenting unexplained chart labels. |
| 2 | Walk through a scanner request. | React requests `/api/scanner`. FastAPI loads each symbol's candles, runs cached synthetic analysis by symbol/timeframe where possible, and returns rows with indicators, signals and source timestamps. |
| 3 | How does Chart differ from Scanner? | The scanner summarizes the universe. The ticker endpoint returns one symbol's full bar series, latest indicators, market-structure events and lifecycle states for the chart. |
| 4 | Why avoid licensed data in the public demo? | Having a data API credential does not establish public redistribution rights. Public mode serves deterministic synthetic fixtures and blocks both replay and live mode, including WebSockets. |
| 5 | What makes synthetic data repeatable? | A stable hash of symbol and timeframe seeds the generator. It combines shared and sector factors with symbol behavior and periodic volatility or volume changes. |
| 6 | What separates replay from synthetic? | Replay serves validated local CSVs with the operator's permitted historical data. Synthetic fixtures are generated and explicitly labeled; modes never silently substitute for one another. |
| 7 | What exactly is private live data? | Opt-in Alpaca IEX equities data with server-side credentials, not the consolidated US feed. Its private WebSocket relays one-minute bars. |
| 8 | How are data failures handled? | Missing or invalid upstream data is rejected or returned as unavailable. Private IEX REST uses bounded retries and a local request budget; stream reconnects are bounded too. |
| 9 | How does caching help? | It avoids regenerating fixtures, rereading unchanged replay CSVs, or refetching every private request within a short interval. Returned bar dictionaries are copied to protect the cache. |
| 10 | What are the key data invariants? | UTC timestamps, finite prices, positive lows, open and close within the candle, and whole nonnegative volume. Backtests require unique, strictly increasing timestamps. |
| 11 | Why are some indicators null? | Warm-up windows may be incomplete, prior volume might be zero, or a denominator may not exist. Null denotes unavailable or undefined, not zero. |
| 12 | How does RSI differ from momentum? | RSI compares smoothed positive and negative moves on a bounded scale. Momentum here is simply the percent change over ten bars. |
| 13 | How does ATR handle overnight gaps? | True range includes the current extremes' distances from the previous close, so ATR can register gaps that a high-minus-low calculation misses. |
| 14 | Why is VWAP only approximate? | The input has aggregate volume rather than trades. The engine weights each bar’s typical price, resets at the UTC date, and reduces to typical price on a one-bar day. |
| 15 | How do you confirm a swing without leaking? | A pivot needs two bars on each side; emit it only when the second right-side bar has closed, retaining a separate timestamp for the pivot. |
| 16 | How do BOS and CHoCH differ? | A BOS is a confirmed pivot break consistent with or establishing direction. A change of character breaks a pivot in the opposite direction to the last break. |
| 17 | How is a sweep distinct from a breakout? | A wick crosses the confirmed level, but the candle closes back inside instead of closing through it. That is a pricing pattern, not proof of orders. |
| 18 | Why does an order block use ATR? | To measure displacement and consolidation relative to local volatility, rather than always requiring the same absolute dollar movement. |
| 19 | How do FVGs form and fill? | The first and third candle wicks do not overlap. Later bars can enter or traverse the gap; a close beyond the far boundary invalidates it under the implemented rules. |
| 20 | Can an 80 score predict an 80% win rate? | No. It's the weighted sum of satisfied conditions. The detector does not perform probability calibration, and synthetic data cannot validate real strategy performance. |
| 21 | Why have separate chart and backtest projections? | A chart can show eventual retests and fills. The backtest sees immutable-at-emission signal snapshots so later state changes cannot influence older decisions. |
| 22 | How is look-ahead tested? | Compare emitted signals for every prefix with the same slice of the complete run. Also check trade entries occur strictly after the signal bar. |
| 23 | How do you model ambiguous stop/target ordering? | OHLCV cannot resolve the sequence, so the simulator assumes the adverse stop happens first. Opening gaps are handled before intrabar thresholds. |
| 24 | What is the train/test split actually doing? | It runs the same config in chronological sections starting with no positions. It compares behavior across periods but does not optimize or tune parameters. |
| 25 | Why compare with buy-and-hold? | A profitable synthetic simulation can still lag the same instrument held passively. Benchmarks and strategy use comparable cost/marking conventions. |
| 26 | How are drawdown and Sharpe different? | Drawdown is the largest percent decline from a running equity peak. Sharpe divides mean periodic equity returns by their sample deviation and annualizes, using a zero risk-free rate here. |
| 27 | Which DB constraints prevent common defects? | Foreign keys enforce sector/security relationships. The candle composite primary key rejects duplicates per symbol/timeframe. Check constraints reject invalid ranges/volumes. |
| 28 | Why use `LAG` and an explicit `ROWS` window? | `LAG` creates prior prices within each ticker. `ROWS BETWEEN 19 PRECEDING AND CURRENT ROW` counts bars, not dates, for the moving average. |
| 29 | How do you avoid comparing mismatched correlation horizons? | Match return pairs by both previous and current timestamps; end-date equality alone could pair a one-bar return with a multi-bar gap. Report how many pairs actually match. |
| 30 | What would you change before production? | Validate corporate-action adjustment, exchange calendars and feeds; profile the scanner and move long-running jobs off request handlers; add durable storage and auth; secure redistribution rights; test on real permitted out-of-sample data. |

## Guided exercise: one change, one query, one test, one commit

1. In a fresh branch (`git switch -c practice/volume-and-quality`), locate the `volume_confirmation` condition in `backend/liquiditylens/quant.py`. Change the cutoff from `1.25` to `1.50`. Don't change the order-block admission floor of `1.0`; confirm you can explain the difference. Document the changed score cutoff locally.
2. Write a failing test first: use the `block_fixture()` in `tests/test_quant.py`. Set the final bar's volume to 130 with its prior mean of 100. The order block should still appear but its volume contribution should be zero. A second case at 150 should earn the contribution. Run `python -m pytest -q tests/test_quant.py`.
3. Add an analytics query to `backend/liquiditylens/analytics.py` for the percent of observed bars with zero volume by sector. Use `securities LEFT JOIN candles` with the timeframe predicate in the `ON` clause. Group by sector and divide a conditional `SUM` by `NULLIF(COUNT(c.time),0)`. Keep null for no observations. Test with a pair of hand-calculated examples, including a sector with no candles.
4. Run the test suite. Open `/docs` while the API is running and verify the modified response with synthetic mode. Inspect `git diff`, stage only intended files, commit with a message such as `Practice: tighten score confirmation and report zero-volume share`, and review `git show --stat`. Be ready to explain the test you wrote without reading it aloud.

## Five-minute walkthrough

- **0:00–0:40:** Define the problem. Point to the synthetic badge. “These are generated candles for a repeatable demo. This is not a live feed, recommendation, or exchange order book.”
- **0:40–1:30:** Open Market Scanner. Pick a symbol, sort or filter rows, explain the difference between the last price change and the pattern score.
- **1:30–2:30:** Open the chart and Signal Explorer. Inspect a detected zone and its component breakdown. Describe formation versus confirmation, then explain why the backtest ignores later lifecycle information.
- **2:30–3:30:** Open Data Analytics. Compare two covered sectors, inspect a correlation and its overlap, and download the analytics CSV if enabled. Mention the compound database key and one window function.
- **3:30–4:35:** Run the Backtesting Lab with the displayed defaults (change the threshold if no trades). Compare strategy and benchmark, show one trade and the chronological split, and explain next-open entry and pessimistic stop priority. Use the actual displayed outcome, positive or negative.
- **4:35–5:00:** Show one causality test and one commit or review you made yourself. Close with a concrete limitation and next step; disclose AI-assisted development.

## Portfolio wording

Use these after you have run the project yourself and can defend what you know. Replace “Developed an AI-assisted portfolio project” with a more precise verb if your role was primarily specification or review. Don't add performance, deployment, or test metrics unless verified.

### Résumé bullets

- Developed an AI-assisted financial analytics portfolio project with FastAPI, React, TypeScript, and SQLite, including a 30-symbol synthetic market scanner and interactive candlestick research dashboard.
- Implemented explainable OHLCV pattern scoring with time-safe swing confirmation, order-block lifecycle tracking, and automated tests for indicator calculations and absence of look-ahead in signal generation.
- Built SQL rolling metrics, sector performance and correlation reports, plus a next-open research simulator with cost, slippage, drawdown and buy-and-hold comparisons.

### LinkedIn project description

LiquidityLens is my AI-assisted market analytics portfolio project. It combines a React/TypeScript dashboard with a FastAPI and SQLite backend to explore how OHLCV patterns, sector analytics, and conservative historical simulations work. The scanner and charts explain the rules behind each score, and the backtester makes timing, fees and slippage assumptions explicit. The demo uses reproducible synthetic data; it is for education and does not place trades or estimate the probability of a profitable trade.

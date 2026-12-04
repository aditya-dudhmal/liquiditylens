# Quantitative methodology

LiquidityLens is an educational research system. Candles contain only open, high, low, close and aggregate volume (OHLCV). They cannot identify actual orders, institutional positions, execution priority or order-book liquidity. The public demo has generated prices, not observations of the labeled securities. A score describes which heuristic conditions passed, not the probability of profit.

## From one candle to a signal

The detector processes chronological, completed candles. Index `i` is the current bar; `ATRₚ` is the ATR at index `i−1`. The chart can show an originating candle and a later confirmation time; the simulator must never read the chart's final lifecycle states.

| Feature | Exact rule |
|---|---|
| Swing high / low | A pivot at `i−2` must exceed all four surrounding highs or fall below all four surrounding lows; ties are not pivots. It becomes observable at `i`. Compare each pivot with the last confirmed pivot on its own side to label higher, lower or equal highs/lows. |
| Break of structure (BOS) | From on or inside the previous confirmed pivot, the close crosses strictly beyond it in the break direction. A pivot can break once. |
| Change of character (CHoCH) | A newly confirmed break in the opposite direction to the last break. A first break establishes direction rather than reversing an unknown trend. |
| Liquidity sweep / failed breakout | After a previous close on or inside an unbroken confirmed pivot, a wick extends outside and the current close returns to or remains inside the level. Above a high is bearish rejection; below a low is bullish rejection. |
| Potential liquidity zone | Two confirmed same-side pivots within `max(0.001 × midpoint, 0.20 × ATRₚ)`; show a band centered on their midpoint with that total width. Highs are the buy-side interpretation; lows are the sell-side. These zones are not entries. |
| Order block | The last three bars' full high-to-low range is at most `2.5 × ATRₚ`. The current close breaks a confirmed pivot and exits that range with a directional real body of at least `0.9 × ATRₚ`. If 20 prior volumes are available, require relative volume of at least 1.0. Use the full range of the most recent opposite-colored candle in the three-bar consolidation. |
| Fair value gap (FVG) | Bullish if `low[i] > high[i−2]`; bearish if `high[i] < low[i−2]`. Gap width is the difference; equal boundaries create no gap. |

Order blocks and gaps track subsequent bars only. An order block records formation and confirmation, and can later be retested, mitigated, invalidated, or expired. A gap records partial and full wick fills. A close beyond the far edge takes precedence over an apparent wick fill, yielding invalidation. A wick reaching the far edge with no such close mitigates the block or fills the gap. Expiration is checked first after 60 bars. The recorded age of a terminal zone is its age when it reached that state. A later state never changes its original signal score.

### Score breakdown

| Factor | Default weight | Condition |
|---|---:|---|
| Market structure | 30 | Current bar broke a confirmed pivot in the signal direction. |
| Volume confirmation | 25 | Volume is at least 1.25× the prior 20-bar mean. |
| Liquidity sweep | 20 | Same-direction sweep occurred on this or one of the previous five bars. |
| Momentum | 15 | Ten-bar return has the same sign as the signal. |
| Trend alignment | 10 | Close is above EMA20 for bullish or below it for bearish. |

Customize the weights without changing the condition definitions. Weights must be finite and nonnegative, with at least one positive. The engine normalizes them to total 100, sums the weights of true conditions, then rounds the displayed score. Missing warm-up evidence never earns points. The API returns component contributions and text grounded in the same flags.

## Indicators

- **SMA20 / EMA20:** Mean of the last 20 closes for SMA. EMA seeds with the period SMA and then applies `EMAₜ = EMAₜ₋₁ + [2/(N+1)] × (closeₜ − EMAₜ₋₁)`.
- **ATR14:** True range is the maximum of the current high minus low, absolute high minus the previous close, and absolute low minus the previous close. Seed the ATR with 14 true ranges; then use Wilder smoothing with alpha `1/14`.
- **RSI14:** Seed with mean gains and mean losses from 14 differences, then Wilder-smooth both. Compute `100 − 100/(1+gain/loss)`. An all-flat window is 50; positive gains with no losses give 100.
- **MACD:** Subtract EMA26 from EMA12; the signal line is EMA9 of available MACD values; histogram is the difference.
- **VWAP proxy:** Within each UTC date, divide cumulative `volume × (high+low+close)/3` by cumulative volume. This is a bar approximation, not trade-level VWAP. With one daily bar it is typical price, not a session VWAP.
- **Relative volume:** Current volume divided by the average of the previous 20 bars, or null when the reference is missing or zero.
- **Bollinger bands:** SMA20 ± twice the population standard deviation of the same window.
- **Momentum:** Ten-bar simple return in percent.
- **Volatility:** Population deviation of 20 log returns, in percent per bar. The separate SQL-backed Analytics view uses sample standard deviation of available simple returns and annualizes it using an approximate bar count. Those are intentionally different measures.

## Backtesting and analytics

Use `signals_by_bar()`, which emits new rule-based signals at the confirming close. A simulator fill cannot use that bar's open, high, or low. Entry uses the next open, with adverse slippage and a per-fill fee. Only one position is allowed. If the next open gaps beyond the stop, exit from the open with slippage rather than inventing a fill at the stop. If both intrabar thresholds could be reached, give priority to the adverse stop; a gap beyond the target does not receive a better-than-target fill. Equity is marked as if closed after estimated exit costs. The final open position is closed inside the chosen window.

The full simulation and chronological train/test comparisons use the same supplied configuration. Each comparison starts flat; there is no optimizer, no train-set fitting, and no proof of generalization. Earlier input may warm up indicators but never fills positions inside a selected window from an earlier signal. Benchmarks buy and hold the same symbol with equivalent opening/marking cost assumptions. Snapshot selection, raw corporate actions, missing bars, spread/liquidity, short borrow and real market impact remain limitations. Zero trades, zero return variance, or no losses can make some ratios undefined; null is preferable to an invented value.

Analytics loads a validated snapshot into SQLite. A window `LAG` computes consecutive time/price pairs per ticker, and a bounded `ROWS` frame produces a rolling mean. Sector comparisons use equal-weight returns for covered tickers with observations on both of the latest two common snapshot timestamps; the aggregate is not an index. Pearson correlations use returns with matching **start and end** times for each pair and report overlap; underdetermined or constant pairs return null rather than zero. Synthetic correlation is a consequence of the fixture design, not evidence about those companies.

"""Causal OHLCV pattern research; no exchange order-book data or predictive claims.

Pass chronological completed candles only. Every signal emitted at close i uses
prices at or before i. A two-bar swing is known at i, not at its pivot i-2.
"""

from __future__ import annotations

from math import isfinite, log
from statistics import fmean, pstdev
from typing import Any

DEFAULT_WEIGHTS = {
    "market_structure": 30,
    "volume_confirmation": 25,
    "liquidity_sweep": 20,
    "momentum": 15,
    "trend_alignment": 10,
}
DISCLAIMER = "OHLCV price-action interpretation; not verified orders or order-book liquidity."
Bar = dict[str, Any]
Item = dict[str, Any]


def _weights(weights: dict[str, float] | None) -> dict[str, float]:
    """Merge overrides with defaults and normalize nonnegative weights to 100."""
    weights = weights or {}
    if set(weights) - set(DEFAULT_WEIGHTS):
        raise ValueError("Unknown scoring factor")
    merged = {**DEFAULT_WEIGHTS, **weights}
    if any(
        isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) or v < 0
        for v in merged.values()
    ):
        raise ValueError("Weights must be finite nonnegative numbers")
    largest = max(merged.values())
    if largest == 0:
        raise ValueError("At least one weight must be positive")
    scaled = {k: v / largest for k, v in merged.items()}
    total = sum(scaled.values())
    return {k: 100 * v / total for k, v in scaled.items()}


def indicator_series(bars: list[Bar]) -> list[Item]:
    """Compute causal indicators with no interpolation or backfilled warm-up.

    EMA uses the period SMA as its seed and alpha=2/(n+1). Wilder ATR 14
    starts from the mean of 14 true ranges; RSI 14 starts from the mean of
    14 price changes. Thereafter Wilder's alpha is 1/14. MACD is EMA12 less
    EMA26 with an EMA9 signal. BB20 is SMA20 +/- twice population standard
    deviation. VWAP is UTC-date cumulative typical-price * volume / volume
    for intraday bars (daily OHLCV yields a per-bar typical price proxy).
    Relative volume is current volume over the previous 20-bar mean; momentum
    is the 10-bar percent return. Volatility is 20-bar sample-window population
    deviation of log returns, in percent per bar, not annualized.
    """
    close = [float(b["close"]) for b in bars]
    volumes = [float(b["volume"]) for b in bars]
    ema = dict.fromkeys((12, 20, 26))
    macd_values: list[float] = []
    macd_signal = atr = avg_up = avg_down = None
    changes: list[float] = []
    tr: list[float] = []
    log_returns: list[float] = []
    result: list[Item] = []
    session = None
    vol_sum = value_sum = 0.0
    for i, b in enumerate(bars):
        c, high, low, v = close[i], float(b["high"]), float(b["low"]), volumes[i]
        prev = close[i - 1] if i else c
        tr.append(max(high - low, abs(high - prev), abs(low - prev)))
        if i:
            changes.append(c - prev)
            log_returns.append(log(c / prev))
        if i == 13:
            atr = fmean(tr)
        elif i > 13 and atr is not None:
            atr = (13 * atr + tr[-1]) / 14
        if i == 14:
            avg_up = fmean(max(x, 0) for x in changes)
            avg_down = fmean(max(-x, 0) for x in changes)
        elif i > 14 and avg_up is not None and avg_down is not None:
            avg_up = (13 * avg_up + max(changes[-1], 0)) / 14
            avg_down = (13 * avg_down + max(-changes[-1], 0)) / 14
        rsi = None
        if avg_up is not None and avg_down is not None:
            rsi = 100 - 100 / (1 + avg_up / avg_down) if avg_down else (100.0 if avg_up else 50.0)
        for period, previous in ema.items():
            if i == period - 1:
                ema[period] = fmean(close[:period])
            elif previous is not None:
                ema[period] = previous + 2 / (period + 1) * (c - previous)
        macd = None
        if ema[12] is not None and ema[26] is not None:
            macd = ema[12] - ema[26]
            macd_values.append(macd)
            if len(macd_values) == 9:
                macd_signal = fmean(macd_values)
            elif macd_signal is not None:
                macd_signal += 0.2 * (macd - macd_signal)
        sma = fmean(close[i - 19 : i + 1]) if i >= 19 else None
        sd = pstdev(close[i - 19 : i + 1]) if sma is not None else None
        previous_volume = fmean(volumes[i - 20 : i]) if i >= 20 else None
        utc_date = str(b["time"])[:10]
        if utc_date != session:
            session = utc_date
            vol_sum = value_sum = 0.0
        vol_sum += v
        value_sum += (high + low + c) / 3 * v
        result.append(
            {
                "rsi": rsi,
                "ema": ema[20],
                "sma": sma,
                "atr": atr,
                "macd": {
                    "value": macd,
                    "signal": macd_signal,
                    "histogram": (
                        macd - macd_signal if macd is not None and macd_signal is not None else None
                    ),
                },
                "vwap": value_sum / vol_sum if vol_sum else None,
                "relative_volume": v / previous_volume if previous_volume else None,
                "bollinger": {"lower": sma - 2 * sd, "middle": sma, "upper": sma + 2 * sd}
                if sma is not None
                else None,
                "momentum": 100 * (c / close[i - 10] - 1) if i >= 10 else None,
                "volatility": 100 * pstdev(log_returns[-20:]) if i >= 20 else None,
            }
        )
    return result


def _run(bars: list[Bar], weights: dict[str, float] | None) -> tuple[Item, dict[int, list[Item]]]:
    scoring = _weights(weights)
    indicators = indicator_series(bars)
    patterns: list[Item] = []
    events: list[Item] = []
    signals: dict[int, list[Item]] = {}
    active: list[Item] = []
    # Each swing has its own consumed flag, preventing repeated breaks of one pivot.
    pivots: dict[str, Item] = {}
    trend = "neutral"
    previous_sweep: dict[str, int] = {"bullish": -1_000, "bearish": -1_000}

    for i, b in enumerate(bars):
        op, h, low, c = (float(b[key]) for key in ("open", "high", "low", "close"))
        time = b["time"]
        ind = indicators[i]
        atr = indicators[i - 1]["atr"] if i else None
        rv = ind["relative_volume"]
        confirmed_before = dict(pivots)
        if i >= 4:
            j = i - 2
            for side in ("high", "low"):
                neighbors = [float(bars[k][side]) for k in (j - 2, j - 1, j + 1, j + 2)]
                price = float(bars[j][side])
                if (side == "high" and price > max(neighbors)) or (
                    side == "low" and price < min(neighbors)
                ):
                    old = pivots.get(side)
                    previous = old["price"] if old else None
                    relation = (
                        "swing_" + side
                        if previous is None
                        else (
                            "higher_" + side
                            if price > previous
                            else "lower_" + side
                            if price < previous
                            else "equal_" + side
                        )
                    )
                    pivots[side] = {
                        "price": price,
                        "time": bars[j]["time"],
                        "broken": False,
                        "old": old["price"] if old else None,
                    }
                    events.append(
                        {
                            "type": relation,
                            "side": side,
                            "price": price,
                            "pivot_time": bars[j]["time"],
                            "time": time,
                            "index": i,
                        }
                    )

        # A close through a previous confirmed pivot is a break; a wick through
        # it followed by a close back inside is a sweep / failed breakout.
        breaks: set[str] = set()
        sweeps: list[tuple[str, float, float, str]] = []
        for side, direction in (("high", "bullish"), ("low", "bearish")):
            pivot = confirmed_before.get(side)
            if not pivot or pivot["broken"]:
                continue
            price = pivot["price"]
            prev_close = float(bars[i - 1]["close"])
            close_break = prev_close <= price < c if side == "high" else prev_close >= price > c
            if close_break:
                kind = "choch" if trend not in ("neutral", direction) else "bos"
                events.append(
                    {"type": kind, "direction": direction, "price": price, "time": time, "index": i}
                )
                breaks.add(direction)
                trend = direction
                pivot["broken"] = True
            elif side == "high" and prev_close <= price and h > price >= c:
                sweeps.append(
                    (
                        "bearish",
                        price,
                        h,
                        "Wick crossed a confirmed high; close rejected the breakout.",
                    )
                )
            elif side == "low" and prev_close >= price and low < price <= c:
                sweeps.append(
                    (
                        "bullish",
                        low,
                        price,
                        "Wick crossed a confirmed low; close rejected the breakout.",
                    )
                )
        for direction, _, _, _ in sweeps:
            previous_sweep[direction] = i

        def emit(
            kind: str,
            direction: str,
            floor: float,
            ceil: float,
            reason: str,
            *,
            origin: int = i,
            tracked: bool = False,
            status: str = "confirmed",
            eligible: bool = True,
            liquidity_side: str | None = None,
        ) -> None:
            momentum = ind["momentum"]
            ema20 = ind["ema"]
            conditions = {
                "market_structure": direction in breaks,
                "volume_confirmation": rv is not None and rv >= 1.25,
                "liquidity_sweep": i - previous_sweep[direction] <= 5,
                "momentum": momentum is not None
                and (momentum > 0 if direction == "bullish" else momentum < 0),
                "trend_alignment": ema20 is not None
                and (c > ema20 if direction == "bullish" else c < ema20),
            }
            contributions = {
                k: round(scoring[k], 4) if met else 0.0 for k, met in conditions.items()
            }
            score = min(100, round(sum(scoring[k] for k, met in conditions.items() if met)))
            names = ", ".join(k.replace("_", " ") for k, met in conditions.items() if met)
            formation = {"status": "formation", "time": bars[origin]["time"]}
            confirmation = {"status": status, "time": time}
            item = {
                "id": f"{kind}-{direction}-{i}-{liquidity_side or ''}",
                "type": kind,
                "direction": direction,
                "time": time,
                "index": i,
                "origin_time": bars[origin]["time"],
                "low": floor,
                "high": ceil,
                "size": ceil - floor,
                "score": score,
                "score_components": contributions,
                "conditions": conditions,
                "explanation": f"{reason} Score factors: {names or 'none'}. {DISCLAIMER}",
                "status": status,
                "status_time": time,
                "age_bars": 0,
                "fill_fraction": 0.0,
                "lifecycle": [formation, confirmation] if tracked else [confirmation],
            }
            if liquidity_side:
                item["liquidity_side"] = liquidity_side
            patterns.append(item)
            if tracked:
                active.append(item)
            if eligible:
                # Snapshot immutable-at-emission fields. The final projection may
                # show later statuses; backtests only consume this map.
                signals.setdefault(i, []).append({**item, "lifecycle": item["lifecycle"][:]})

        # Update existing zones before creating new ones: formation bars cannot
        # retest or fill themselves. Close-cross invalidation precedes wick fill.
        remaining: list[Item] = []
        for item in active:
            age = i - item["index"]
            bottom, top = item["low"], item["high"]
            bull = item["direction"] == "bullish"
            status = item["status"]
            updated = status
            item["age_bars"] = age
            crossed = c < bottom if bull else c > top
            overlaps = h >= bottom and low <= top
            if age >= 60:
                updated = "expired"
            elif crossed:
                updated = "invalidated"
            elif overlaps:
                touch = low <= bottom if bull else h >= top
                width = top - bottom
                depth = top - low if bull else h - bottom
                fraction = min(1.0, max(0.0, depth / width)) if width else float(touch)
                item["fill_fraction"] = max(item["fill_fraction"], fraction)
                if touch:
                    updated = "filled" if item["type"] == "fair_value_gap" else "mitigated"
                elif item["type"] == "fair_value_gap" and fraction > 0:
                    updated = "partial_fill"
                elif item["type"] == "order_block":
                    updated = "retested"
            if updated != status:
                item["status"] = updated
                item["status_time"] = time
                item["lifecycle"].append({"status": updated, "time": time})
            if updated not in {"invalidated", "expired", "filled", "mitigated"}:
                remaining.append(item)
        active = remaining

        for direction, floor, ceil, reason in sweeps:
            emit("liquidity_sweep", direction, floor, ceil, reason)

        if atr is not None and atr > 0:
            # Equal highs/lows are two confirmed swings within max(0.1% of
            # midpoint, 0.20 * prior ATR). Buy-side/sell-side describes location,
            # not a prediction of actual liquidity or where actual orders sit.
            for side, direction in (("high", "bearish"), ("low", "bullish")):
                pivot = pivots.get(side)
                if not pivot or pivot is confirmed_before.get(side) or pivot["old"] is None:
                    continue
                p, q = pivot["price"], pivot["old"]
                midpoint = (p + q) / 2
                tol = max(0.001 * midpoint, 0.20 * atr)
                if abs(p - q) <= tol:
                    label = "buy_side" if side == "high" else "sell_side"
                    emit(
                        "liquidity_zone",
                        direction,
                        midpoint - tol / 2,
                        midpoint + tol / 2,
                        f"Two confirmed swing {side}s were within {tol:.3g} price units.",
                        origin=i - 2,
                        eligible=False,
                        liquidity_side=label,
                    )

            # Original order block rule: the previous 3 bars' full range must
            # be <= 2.5 prior ATR, with at least one opposite close. Index i
            # then needs a structure break and a body >= 0.9 prior ATR, closing
            # outside the consolidation. Relative volume <1.0 rejects it
            # when a 20-bar volume reference is available; >=1.25 scores.
            if i >= 3 and (rv is None or rv >= 1.0):
                region = bars[i - 3 : i]
                floor = min(float(x["low"]) for x in region)
                ceil = max(float(x["high"]) for x in region)
                if ceil - floor <= 2.5 * atr:
                    for direction in sorted(breaks):
                        bullish = direction == "bullish"
                        displacement = c - op if bullish else op - c
                        breakout = c > ceil if bullish else c < floor
                        if displacement < 0.9 * atr or not breakout:
                            continue
                        for j in range(i - 1, i - 4, -1):
                            x = bars[j]
                            opposite = x["close"] < x["open"] if bullish else x["close"] > x["open"]
                            if opposite:
                                reason = (
                                    "Three-candle consolidation preceded a confirmed swing break. "
                                    f"The displacement body was {displacement / atr:.2f}× prior ATR; "
                                    f"relative volume was {f'{rv:.2f}×' if rv is not None else 'not yet available'}."
                                )
                                emit(
                                    "order_block",
                                    direction,
                                    float(x["low"]),
                                    float(x["high"]),
                                    reason,
                                    origin=j,
                                    tracked=True,
                                )
                                break

        if i >= 2:
            # Strict three-candle gaps between the wicks of i-2 and i;
            # detected at the close of i. Empty (touching) gaps are excluded.
            old_high, old_low = (float(bars[i - 2][key]) for key in ("high", "low"))
            if low > old_high:
                emit(
                    "fair_value_gap",
                    "bullish",
                    old_high,
                    low,
                    "Third candle's low was above the first candle's high.",
                    origin=i - 2,
                    tracked=True,
                )
            if h < old_low:
                emit(
                    "fair_value_gap",
                    "bearish",
                    h,
                    old_low,
                    "Third candle's high was below the first candle's low.",
                    origin=i - 2,
                    tracked=True,
                )

    return {
        "indicators": indicators[-1]
        if indicators
        else {
            "rsi": None,
            "macd": None,
            "ema": None,
            "sma": None,
            "atr": None,
            "vwap": None,
            "relative_volume": None,
            "bollinger": None,
            "momentum": None,
            "volatility": None,
        },
        "trend": trend,
        "patterns": patterns,
        "structure": events,
        "disclaimer": DISCLAIMER,
        "weights": scoring,
    }, signals


def analyze(bars: list[Bar], weights: dict[str, float] | None = None) -> Item:
    """Provide latest indicators and final lifecycle states for research display."""
    return _run(bars, weights)[0]


def signals_by_bar(
    bars: list[Bar], weights: dict[str, float] | None = None
) -> dict[int, list[Item]]:
    """Provide sparse zero-based close-time signals without forward lifecycle data."""
    return _run(bars, weights)[1]

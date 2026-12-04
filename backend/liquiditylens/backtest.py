"""Deterministic, single-symbol research simulation with no brokerage integration."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import math
from statistics import mean, stdev
from typing import Any

from .quant import signals_by_bar


@dataclass(frozen=True)
class Config:
    initial_capital: float = 10_000
    score_threshold: float = 45
    position_size_pct: float = 25
    stop_loss_pct: float = 3
    take_profit_pct: float = 6
    transaction_cost_bps: float = 5
    slippage_bps: float = 3
    split_pct: float = 70
    direction: str = "long"
    pattern: str = "any"
    timeframe: str = "1D"
    exit_on_opposite: bool = True
    max_hold_bars: int = 20

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> Config:
        numbers = {
            "initial_capital": (1, 1_000_000_000), "score_threshold": (0, 100),
            "position_size_pct": (0.01, 100), "stop_loss_pct": (0.01, 99),
            "take_profit_pct": (0.01, 99), "transaction_cost_bps": (0, 500),
            "slippage_bps": (0, 500), "split_pct": (10, 90), "max_hold_bars": (1, 1000),
        }
        values: dict[str, Any] = {}
        for key, (lo, hi) in numbers.items():
            value = raw.get(key, getattr(cls, key))
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not lo <= value <= hi:
                raise ValueError(f"{key} must be a finite number from {lo} to {hi}")
            values[key] = value
        hold = values["max_hold_bars"]
        if int(hold) != hold:
            raise ValueError("max_hold_bars must be an integer")
        values["max_hold_bars"] = int(hold)
        direction = raw.get("direction", cls.direction)
        if direction not in ("long", "short", "both"):
            raise ValueError("direction must be long, short, or both")
        pattern = raw.get("pattern", cls.pattern)
        if pattern not in ("any", "order_block", "liquidity_sweep", "fair_value_gap"):
            raise ValueError("unsupported pattern")
        timeframe = str(raw.get("timeframe", cls.timeframe)).upper()
        if timeframe not in ("1D", "1DAY", "1H", "1HOUR", "60MIN", "15MIN", "15M"):
            raise ValueError("unsupported timeframe")
        exit_on_opposite = raw.get("exit_on_opposite", cls.exit_on_opposite)
        if type(exit_on_opposite) is not bool:
            raise ValueError("exit_on_opposite must be true or false")
        return cls(**values, direction=direction, pattern=pattern, timeframe=timeframe,
                   exit_on_opposite=exit_on_opposite)

    @property
    def periods(self) -> int:
        return 252 * (26 if self.timeframe in ("15MIN", "15M") else
                      7 if self.timeframe in ("1H", "1HOUR", "60MIN") else 1)


@dataclass(frozen=True)
class Position:
    index: int
    time: str
    signal_time: str
    signal_type: str
    sign: int
    fill: float
    quantity: float
    fee: float


def _date(raw: Any) -> date:
    try:
        return date.fromisoformat(raw)
    except (ValueError, TypeError) as exc:
        raise ValueError("date bounds must be ISO calendar dates (YYYY-MM-DD)") from exc


def _timestamp(value: Any) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError("timezone is missing")
        return parsed
    except (AttributeError, ValueError, TypeError) as exc:
        raise ValueError("bar time must be an ISO 8601 timestamp with timezone") from exc


def _checked(bars: list[dict[str, Any]]) -> list[date]:
    dates: list[date] = []
    previous = None
    for bar in bars:
        stamp = _timestamp(bar.get("time"))
        if previous is not None and stamp <= previous:
            raise ValueError("bars must be unique and sorted chronologically")
        previous = stamp
        dates.append(stamp.date())
        op, hi, lo, close = (bar.get(key) for key in ("open", "high", "low", "close"))
        if (any(isinstance(p, bool) or not isinstance(p, (int, float)) or
                not math.isfinite(p) or p <= 0 for p in (op, hi, lo, close)) or
                not lo <= min(op, close) <= max(op, close) <= hi):
            raise ValueError("bars require positive finite and internally consistent OHLC prices")
        volume = bar.get("volume")
        if (isinstance(volume, bool) or not isinstance(volume, (int, float)) or
                not math.isfinite(volume) or volume < 0):
            raise ValueError("bars require finite nonnegative volume")
    return dates


def _metrics(curve: list[dict[str, Any]], trades: list[dict[str, Any]], cfg: Config) -> dict[str, Any]:
    equity = [cfg.initial_capital, *(row["equity"] for row in curve)]
    values = []
    peak = cfg.initial_capital
    drawdown = 0.0
    for prev, current in zip(equity, equity[1:]):
        if prev > 0:
            values.append(current / prev - 1)
        peak = max(peak, current)
        drawdown = max(drawdown, 1 - current / peak)
    strategy = equity[-1] / cfg.initial_capital - 1
    # Short windows can extrapolate misleadingly and bankruptcy has no meaningful Sharpe.
    annualized = None
    if len(curve) >= max(20, cfg.periods // 12) and equity[-1] > 0:
        exponent = math.log(equity[-1] / cfg.initial_capital) * cfg.periods / len(curve)
        if exponent < 50:
            annualized = math.expm1(exponent)
    sigma = stdev(values) if len(values) >= 2 else 0.0
    gains = [trade["pnl"] for trade in trades if trade["pnl"] > 0]
    losses = [trade["pnl"] for trade in trades if trade["pnl"] < 0]
    benchmark = curve[-1]["benchmark"] / cfg.initial_capital - 1 if curve else 0.0
    return {
        "total_return": 100 * strategy,
        "annualized_return": None if annualized is None else 100 * annualized,
        "max_drawdown": 100 * drawdown,
        "sharpe_ratio": mean(values) / sigma * math.sqrt(cfg.periods) if sigma > 1e-12 else None,
        "win_rate": 100 * len(gains) / len(trades) if trades else None,
        "profit_factor": sum(gains) / -sum(losses) if losses else None,
        "average_gain": mean(gains) if gains else None,
        "average_loss": mean(losses) if losses else None,
        "trade_count": len(trades),
        "benchmark_return": 100 * benchmark,
        "ending_equity": equity[-1],
    }


def _simulate(bars: list[dict[str, Any]], signals: dict[int, list[dict[str, Any]]],
              start: int, stop: int, cfg: Config) -> dict[str, Any]:
    if stop <= start:
        return {"metrics": _metrics([], [], cfg), "equity_curve": [], "trades": []}
    cash = cfg.initial_capital
    cost, slip = cfg.transaction_cost_bps / 10_000, cfg.slippage_bps / 10_000
    position: Position | None = None
    trades: list[dict[str, Any]] = []
    curve: list[dict[str, Any]] = []
    benchmark_quantity = cash / (bars[start]["open"] * (1 + slip) * (1 + cost))

    def fill_exit(raw: float, why: str, index: int) -> None:
        nonlocal position, cash
        assert position is not None
        p = position
        fill = raw * (1 - p.sign * slip)
        close_fee = p.quantity * fill * cost
        pnl = p.sign * (fill - p.fill) * p.quantity - p.fee - close_fee
        cash += pnl + p.fee  # opening fee was deducted when the position opened
        trades.append({
            "entry_time": p.time, "exit_time": bars[index]["time"], "signal_time": p.signal_time,
            "pattern": p.signal_type, "side": "long" if p.sign == 1 else "short",
            "entry_price": p.fill, "exit_price": fill, "quantity": p.quantity,
            "pnl": pnl, "return_pct": 100 * pnl / (p.fill * p.quantity), "reason": why,
            "fees": p.fee + close_fee,
        })
        position = None

    for index in range(start, stop):
        bar = bars[index]
        eligible = [
            obj for obj in signals.get(index - 1, [])
            if index > start and obj.get("direction") in ("bullish", "bearish") and
            obj.get("score", -1) >= cfg.score_threshold and
            (cfg.pattern == "any" or obj.get("type") == cfg.pattern)
        ]
        eligible.sort(key=lambda obj: (-obj["score"], obj.get("type", ""), obj["direction"]))
        opened = bar["open"]
        had_position = position is not None
        if position:
            # A known opening gap trumps any pending discretionary exit.
            threshold_stop = position.fill * (1 - position.sign * cfg.stop_loss_pct / 100)
            threshold_take = position.fill * (1 + position.sign * cfg.take_profit_pct / 100)
            if position.sign * (opened - threshold_stop) <= 0:
                fill_exit(opened, "stop_gap", index)
            elif position.sign * (opened - threshold_take) >= 0:
                fill_exit(threshold_take, "target_gap", index)
            elif cfg.exit_on_opposite and any(
                (obj["direction"] == "bullish") != (position.sign == 1) for obj in eligible
            ):
                fill_exit(opened, "opposite_signal", index)
            elif index - position.index >= cfg.max_hold_bars:
                fill_exit(opened, "max_holding", index)
        if not had_position and cash > 0:
            entry = next((obj for obj in eligible if cfg.direction == "both" or
                          (obj["direction"] == "bullish") == (cfg.direction == "long")), None)
            if entry:
                sign = 1 if entry["direction"] == "bullish" else -1
                fill = opened * (1 + sign * slip)
                quantity = cash * cfg.position_size_pct / 100 / (fill * (1 + cost))
                fee = quantity * fill * cost
                cash -= fee
                position = Position(index, bar["time"], bars[index - 1]["time"],
                                    entry["type"], sign, fill, quantity, fee)
                first_stop = fill * (1 - sign * cfg.stop_loss_pct / 100)
                if sign * (opened - first_stop) <= 0:
                    fill_exit(opened, "entry_stop", index)
        if position:
            threshold_stop = position.fill * (1 - position.sign * cfg.stop_loss_pct / 100)
            threshold_take = position.fill * (1 + position.sign * cfg.take_profit_pct / 100)
            adverse = bar["low"] if position.sign == 1 else bar["high"]
            favorable = bar["high"] if position.sign == 1 else bar["low"]
            if position.sign * (adverse - threshold_stop) <= 0:
                fill_exit(threshold_stop, "stop_loss", index)
            elif position.sign * (favorable - threshold_take) >= 0:
                fill_exit(threshold_take, "take_profit", index)
            elif index == stop - 1:
                fill_exit(bar["close"], "end_of_window", index)
        mark = cash
        if position:
            marked_exit = bar["close"] * (1 - position.sign * slip)
            mark += position.sign * (marked_exit - position.fill) * position.quantity
            mark -= position.quantity * marked_exit * cost
        benchmark = benchmark_quantity * bar["close"] * (1 - slip) * (1 - cost)
        curve.append({"time": bar["time"], "equity": mark, "benchmark": benchmark})
    return {"metrics": _metrics(curve, trades, cfg), "equity_curve": curve, "trades": trades}


def run_backtest(bars: list[dict[str, Any]], config: dict[str, Any]) -> dict[str, Any]:
    """Evaluate confirmed close signals only from the following bar's open onward.

    Date bounds are inclusive UTC/calendar timestamp dates. Earlier bars can warm up
    indicators; they cannot produce fills in a selected window. In/out-of-sample
    segments start flat, with identical config and no parameter fitting.
    """
    cfg = Config.parse(config)
    dates = _checked(bars)
    start_value = config.get("start_date", config.get("start"))
    end_value = config.get("end_date", config.get("end"))
    first = _date(start_value) if start_value else date.min
    last = _date(end_value) if end_value else date.max
    if first > last:
        raise ValueError("start_date must be on or before end_date")
    start = next((i for i, item in enumerate(dates) if item >= first), len(dates))
    stop = next((i for i, item in enumerate(dates) if item > last), len(dates))
    if stop - start < 3:
        raise ValueError("not enough candles in the chosen date range (minimum 3)")
    signals = signals_by_bar(bars[:stop], weights=config.get("weights"))
    split = start + min(stop - start - 1, max(1, int((stop - start) * cfg.split_pct / 100)))
    full = _simulate(bars, signals, start, stop, cfg)
    segments = {}
    for name, lo, hi in (("train", start, split), ("test", split, stop)):
        result = _simulate(bars, signals, lo, hi, cfg)
        segments[name] = {"start": bars[lo]["time"], "end": bars[hi - 1]["time"],
                          "bars": hi - lo, "metrics": result["metrics"]}
    return {**full, **segments, "start": bars[start]["time"], "end": bars[stop - 1]["time"],
            "bars": stop - start, "split_pct": cfg.split_pct,
            "methodology": "Confirmed close signals enter next open; adverse stop wins ambiguous intrabar fills. "
                           "No financial orders are sent. Train/test are chronological and start flat."}

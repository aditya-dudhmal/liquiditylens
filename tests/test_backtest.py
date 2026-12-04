"""Backtest behavior on fixed OHLC fixtures, independent of detector internals."""
from datetime import datetime, timedelta, timezone

import pytest

from liquiditylens import backtest as bt


def rows(*prices):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return [{
        "time": (start + timedelta(days=i)).isoformat(), "open": op, "high": hi,
        "low": lo, "close": close, "volume": 100,
    } for i, (op, hi, lo, close) in enumerate(prices)]


def plain(n=5, price=100):
    return rows(*([(price, price, price, price)] * n))


def event(direction="bullish", score=80, kind="order_block"):
    return {"type": kind, "score": score, "direction": direction}


def run(monkeypatch, series, signals, **config):
    monkeypatch.setattr(bt, "signals_by_bar", lambda bars, weights=None: signals)
    return bt.run_backtest(series, {
        "initial_capital": 1000, "position_size_pct": 100,
        "slippage_bps": 0, "transaction_cost_bps": 0, **config,
    })


def test_signal_enters_only_at_following_open(monkeypatch):
    bars = rows((100, 150, 100, 150), (110, 111, 107, 110), (110, 111, 109, 110))
    result = run(monkeypatch, bars, {0: [event()]}, stop_loss_pct=15)
    trade = result["trades"][0]
    assert trade["signal_time"] == bars[0]["time"]
    assert trade["entry_time"] == bars[1]["time"]
    assert trade["entry_price"] == 110
    assert trade["reason"] == "end_of_window"


def test_last_bar_signal_never_fills(monkeypatch):
    result = run(monkeypatch, plain(), {4: [event()]})
    assert result["trades"] == []
    assert result["metrics"]["total_return"] == 0


def test_both_intrabar_thresholds_stop_first(monkeypatch):
    bars = rows((100, 100, 100, 100), (100, 110, 90, 100), (100, 100, 100, 100))
    trade = run(monkeypatch, bars, {0: [event()]}, stop_loss_pct=5,
                take_profit_pct=5)["trades"][0]
    assert trade["reason"] == "stop_loss"
    assert trade["exit_price"] == 95
    assert trade["pnl"] == -50


def test_adverse_gap_fills_at_open(monkeypatch):
    bars = rows((100, 100, 100, 100), (100, 101, 99, 100), (75, 85, 70, 75))
    trade = run(monkeypatch, bars, {0: [event()]})["trades"][0]
    assert trade["reason"] == "stop_gap"
    assert trade["exit_price"] == 75


def test_favorable_gap_fills_no_better_than_target(monkeypatch):
    bars = rows((100, 100, 100, 100), (100, 101, 99, 100), (130, 135, 125, 131))
    trade = run(monkeypatch, bars, {0: [event()]})["trades"][0]
    assert trade["reason"] == "target_gap"
    assert trade["exit_price"] == 106


def test_short_gap_loses_when_price_rises(monkeypatch):
    bars = rows((100, 100, 100, 100), (100, 101, 99, 100), (130, 135, 125, 131))
    trade = run(monkeypatch, bars, {0: [event("bearish")]}, direction="both")["trades"][0]
    assert trade["side"] == "short"
    assert trade["reason"] == "stop_gap"
    assert trade["pnl"] == -300


def test_cost_and_slippage_reduce_flat_trade_equity_and_benchmark(monkeypatch):
    result = run(monkeypatch, plain(), {0: [event()]}, transaction_cost_bps=10, slippage_bps=20)
    trade = result["trades"][0]
    assert trade["entry_price"] == pytest.approx(100.2)
    assert trade["exit_price"] == pytest.approx(99.8)
    assert trade["fees"] > 0 and trade["pnl"] < 0
    assert result["metrics"]["ending_equity"] == pytest.approx(1000 + trade["pnl"])
    assert result["metrics"]["benchmark_return"] == pytest.approx(result["metrics"]["total_return"])


def test_zero_strategy_return_but_independent_benchmark_profit(monkeypatch):
    bars = rows((100, 100, 100, 100), (110, 110, 110, 110), (120, 120, 120, 120))
    result = run(monkeypatch, bars, {})
    assert result["metrics"]["benchmark_return"] == pytest.approx(20)
    assert result["metrics"]["total_return"] == 0


def test_opposite_signal_closes_without_sameday_reversal(monkeypatch):
    bars = plain(6)
    result = run(monkeypatch, bars, {0: [event()], 1: [event("bearish")]}, direction="both")
    assert len(result["trades"]) == 1
    assert result["trades"][0]["exit_time"] == bars[2]["time"]
    assert result["trades"][0]["reason"] == "opposite_signal"


def test_holding_cap_exits_at_open(monkeypatch):
    bars = plain(6)
    result = run(monkeypatch, bars, {0: [event()], 1: [event()]}, max_hold_bars=2)
    assert result["trades"][0]["exit_time"] == bars[3]["time"]
    assert result["trades"][0]["reason"] == "max_holding"


def test_pattern_score_and_direction_filter(monkeypatch):
    result = run(monkeypatch, plain(6), {0: [event("bearish", 99)], 1: [event(score=40)],
                 2: [event(kind="fair_value_gap")]}, pattern="order_block", score_threshold=50)
    assert result["trades"] == []


def test_window_allows_indicator_warmup_not_pre_window_entries(monkeypatch):
    bars = plain(8)
    result = run(monkeypatch, bars, {1: [event()], 2: [event()]},
                 start_date="2026-01-03", end_date="2026-01-06")
    assert result["bars"] == 4
    assert result["trades"][0]["entry_time"] == bars[3]["time"]


def test_split_evaluates_segments_flat_and_disjoint(monkeypatch):
    bars = plain(10)
    result = run(monkeypatch, bars, {3: [event()], 4: [event()]}, split_pct=50)
    assert result["train"]["end"] == bars[4]["time"]
    assert result["test"]["start"] == bars[5]["time"]
    assert result["test"]["metrics"]["trade_count"] == 0


def test_detector_uses_no_bars_after_requested_window(monkeypatch):
    bars = plain(8)
    received = []
    monkeypatch.setattr(bt, "signals_by_bar", lambda data, weights=None: received.extend(data) or {})
    bt.run_backtest(bars, {"end_date": "2026-01-04"})
    assert received == bars[:4]


@pytest.mark.parametrize("key,value", [
    ("initial_capital", float("inf")), ("slippage_bps", -1), ("position_size_pct", 101),
    ("score_threshold", True), ("pattern", "unknown"), ("direction", "unknown"),
    ("split_pct", 95), ("timeframe", "1s"), ("max_hold_bars", 2.5),
    ("exit_on_opposite", 1),
])
def test_invalid_config_rejected(monkeypatch, key, value):
    with pytest.raises(ValueError):
        run(monkeypatch, plain(), {}, **{key: value})


@pytest.mark.parametrize("key,value", [
    ("time", "bad"), ("close", 0), ("low", 150), ("high", float("nan")), ("volume", -20),
])
def test_invalid_bars_rejected(monkeypatch, key, value):
    bars = plain()
    bars[0][key] = value
    with pytest.raises(ValueError):
        run(monkeypatch, bars, {})


def test_duplicate_bars_rejected(monkeypatch):
    bars = plain()
    bars[1]["time"] = bars[0]["time"]
    with pytest.raises(ValueError, match="chronologically"):
        run(monkeypatch, bars, {})


def test_zero_trade_undefined_metrics_are_json_safe(monkeypatch):
    report = run(monkeypatch, plain(), {})
    assert report["metrics"]["profit_factor"] is None
    assert report["metrics"]["win_rate"] is None
    assert report["metrics"]["sharpe_ratio"] is None
    assert report["metrics"]["annualized_return"] is None


def test_drawdown_includes_starting_equity(monkeypatch):
    bars = rows((100, 100, 100, 100), (100, 106, 90, 100), (100, 100, 100, 100))
    report = run(monkeypatch, bars, {0: [event()]}, stop_loss_pct=5)
    assert report["metrics"]["max_drawdown"] == pytest.approx(5)
    assert report["metrics"]["average_loss"] == -50
    assert report["metrics"]["win_rate"] == 0

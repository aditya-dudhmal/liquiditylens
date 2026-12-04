"""Independent reference fixtures for the LiquidityLens quote research engine."""

from datetime import datetime, timedelta, timezone
import unittest

from liquiditylens.quant import analyze, indicator_series, signals_by_bar


def bar(i, op=100.0, high=101.0, low=99.0, close=100.0, volume=100):
    date = datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(days=i)
    return {
        "time": date.isoformat(),
        "open": op,
        "high": high,
        "low": low,
        "close": close,
        "volume": volume,
    }


def block_fixture():
    bars = [bar(i) for i in range(23)]
    bars[14] = bar(14, high=103)
    bars[21] = bar(21, op=100.3, high=100.5, low=99.5, close=100)
    bars[22] = bar(22, op=100, high=104.5, low=99.8, close=104, volume=200)
    return bars


class Indicators(unittest.TestCase):
    def test_empty_has_explicit_null(self):
        self.assertIsNone(analyze([])["indicators"]["rsi"])
        self.assertEqual(signals_by_bar([]), {})

    def test_constant_price_and_rsi_warmup(self):
        data = indicator_series([bar(i) for i in range(35)])
        self.assertIsNone(data[13]["rsi"])
        self.assertEqual(data[14]["rsi"], 50)
        self.assertEqual(data[-1]["volatility"], 0)
        self.assertEqual(data[-1]["bollinger"], {"lower": 100, "middle": 100, "upper": 100})
        self.assertEqual(data[-1]["macd"], {"value": 0, "signal": 0, "histogram": 0})

    def test_linear_ramp_reference_values(self):
        bars = [bar(i, 100 + i, 101 + i, 99 + i, 100 + i) for i in range(35)]
        first, final = indicator_series(bars)[19], indicator_series(bars)[-1]
        self.assertAlmostEqual(first["sma"], 109.5)
        self.assertAlmostEqual(first["ema"], 109.5)
        self.assertAlmostEqual(final["rsi"], 100)
        self.assertAlmostEqual(final["macd"]["value"], 7)
        self.assertAlmostEqual(final["macd"]["signal"], 7)
        self.assertAlmostEqual(final["momentum"], (134 / 124 - 1) * 100)

    def test_declining_rsi_is_zero(self):
        bars = [bar(i, 100 - i, 101 - i, 99 - i, 100 - i) for i in range(21)]
        self.assertEqual(indicator_series(bars)[-1]["rsi"], 0)

    def test_atr_counts_overnight_gap(self):
        bars = [bar(i) for i in range(14)] + [bar(14, 109, 111, 109, 110)]
        values = indicator_series(bars)
        self.assertIsNone(values[12]["atr"])
        self.assertEqual(values[13]["atr"], 2)
        self.assertAlmostEqual(values[14]["atr"], (13 * 2 + 11) / 14)

    def test_relative_volume_uses_prior_only(self):
        bars = [bar(i) for i in range(20)] + [bar(20, volume=250)]
        self.assertEqual(indicator_series(bars)[-1]["relative_volume"], 2.5)

    def test_zero_volume_is_graceful(self):
        bars = [bar(i, volume=0) for i in range(21)]
        data = indicator_series(bars)[-1]
        self.assertIsNone(data["vwap"])
        self.assertIsNone(data["relative_volume"])

    def test_vwap_weights_and_resets(self):
        bars = [bar(0, 100, 100, 100, 100, 1), bar(0, 110, 110, 110, 110, 3), bar(1)]
        bars[1]["time"] = "2025-01-01T01:00:00+00:00"
        values = indicator_series(bars)
        self.assertEqual(values[1]["vwap"], 107.5)
        self.assertEqual(values[2]["vwap"], 100)


class Patterns(unittest.TestCase):
    def test_swing_available_two_bars_after_pivot(self):
        bars = [bar(i) for i in range(5)]
        bars[2] = bar(2, high=107)
        self.assertFalse(analyze(bars[:4])["structure"])
        swing = analyze(bars)["structure"][0]
        self.assertEqual(swing["type"], "swing_high")
        self.assertEqual(swing["time"], bars[4]["time"])
        self.assertEqual(swing["pivot_time"], bars[2]["time"])

    def test_order_block_detects_structure_volume_and_displacement(self):
        signals = signals_by_bar(block_fixture())
        result = next(x for x in signals[22] if x["type"] == "order_block")
        self.assertEqual(result["low"], 99.5)
        self.assertEqual(result["high"], 100.5)
        self.assertEqual(result["direction"], "bullish")
        self.assertTrue(result["conditions"]["market_structure"])
        self.assertTrue(result["conditions"]["volume_confirmation"])

    def test_mirrored_fixture_produces_bearish_order_block(self):
        mirrored = [
            {
                **b,
                "open": 200 - b["open"],
                "close": 200 - b["close"],
                "high": 200 - b["low"],
                "low": 200 - b["high"],
            }
            for b in block_fixture()
        ]
        order_block = next(x for x in signals_by_bar(mirrored)[22] if x["type"] == "order_block")
        self.assertEqual(order_block["direction"], "bearish")
        self.assertEqual(analyze(mirrored)["trend"], "bearish")

    def test_equal_highs_form_inferred_buy_side_zone(self):
        fixture = [bar(i) for i in range(23)]
        fixture[14] = bar(14, high=103)
        fixture[20] = bar(20, high=103)
        zone = next(x for x in analyze(fixture)["patterns"] if x["type"] == "liquidity_zone")
        self.assertEqual(zone["liquidity_side"], "buy_side")
        self.assertEqual(zone["index"], 22)
        self.assertNotIn("liquidity_zone", [x["type"] for x in signals_by_bar(fixture).get(22, [])])

    def test_opposite_confirmed_break_marks_change_of_character(self):
        fixture = block_fixture()
        fixture[15] = bar(15, low=97)
        fixture.append(bar(23, 104, 104, 96, 96))
        result = analyze(fixture)
        breaks = [
            (x["type"], x["direction"])
            for x in result["structure"]
            if x["type"] in {"bos", "choch"}
        ]
        self.assertEqual(breaks, [("bos", "bullish"), ("choch", "bearish")])
        self.assertEqual(result["trend"], "bearish")

    def test_order_block_rejects_weak_volume(self):
        fixture = block_fixture()
        fixture[-1]["volume"] = 50
        self.assertNotIn("order_block", [x["type"] for x in signals_by_bar(fixture).get(22, [])])

    def test_order_block_lifecycle(self):
        fixture = block_fixture()
        fixture.extend([bar(23, 104, 104, 100.2, 101), bar(24, 101, 101, 99.4, 100)])
        order_block = next(x for x in analyze(fixture)["patterns"] if x["type"] == "order_block")
        self.assertEqual(order_block["status"], "mitigated")
        self.assertEqual(
            [e["status"] for e in order_block["lifecycle"]],
            ["formation", "confirmed", "retested", "mitigated"],
        )

    def test_order_block_close_beyond_price_invalidates(self):
        fixture = block_fixture() + [bar(23, 104, 104, 98, 98)]
        order_block = next(x for x in analyze(fixture)["patterns"] if x["type"] == "order_block")
        self.assertEqual(order_block["status"], "invalidated")

    def test_order_block_expires_after_sixty_bars(self):
        fixture = block_fixture() + [bar(i, 103, 105, 102, 103) for i in range(23, 83)]
        order_block = next(x for x in analyze(fixture)["patterns"] if x["type"] == "order_block")
        self.assertEqual(order_block["status"], "expired")
        self.assertEqual(order_block["age_bars"], 60)

    def test_failed_breakout_becomes_bearish_sweep(self):
        fixture = block_fixture()[:20] + [bar(20, high=104, close=102)]
        result = signals_by_bar(fixture)[20]
        sweep = next(x for x in result if x["type"] == "liquidity_sweep")
        self.assertEqual(sweep["direction"], "bearish")
        self.assertEqual((sweep["low"], sweep["high"]), (103, 104))
        self.assertIn("not verified orders", sweep["explanation"])

    def test_fair_value_gap_fills_and_signal_stays_initial(self):
        fixture = [
            bar(0),
            bar(1, 102, 104, 101, 103),
            bar(2, 104, 105, 103, 104),
            bar(3, 104, 104, 102, 103),
            bar(4, 103, 104, 100, 102),
        ]
        gap = next(x for x in analyze(fixture)["patterns"] if x["index"] == 2)
        snapshot = signals_by_bar(fixture)[2][0]
        self.assertEqual(snapshot["status"], "confirmed")
        self.assertEqual(gap["status"], "filled")
        self.assertEqual(gap["fill_fraction"], 1)
        self.assertEqual(
            [s["status"] for s in gap["lifecycle"]],
            ["formation", "confirmed", "partial_fill", "filled"],
        )

    def test_downward_three_candle_gap_direction(self):
        fixture = [bar(0), bar(1, 100, 101, 97, 98), bar(2, 97, 98, 96, 97)]
        gap = signals_by_bar(fixture)[2][0]
        self.assertEqual((gap["direction"], gap["low"], gap["high"]), ("bearish", 98, 99))

    def test_touching_candles_do_not_create_gap(self):
        fixture = [bar(0), bar(1), bar(2, 101, 102, 101, 102)]
        self.assertFalse(signals_by_bar(fixture))

    def test_signals_prefix_invariant(self):
        fixture = block_fixture() + [bar(23, 104, 104, 99, 100)]
        complete = signals_by_bar(fixture)
        for n in range(1, len(fixture) + 1):
            self.assertEqual(
                signals_by_bar(fixture[:n]), {k: v for k, v in complete.items() if k < n}
            )

    def test_scoring_overrides_normalize_to_integer_range(self):
        weights = {
            "market_structure": 1,
            "volume_confirmation": 0,
            "liquidity_sweep": 0,
            "momentum": 0,
            "trend_alignment": 0,
        }
        result = signals_by_bar(block_fixture(), weights)[22]
        order_block = next(x for x in result if x["type"] == "order_block")
        self.assertEqual(order_block["score"], 100)
        self.assertEqual(order_block["score_components"]["market_structure"], 100)

    def test_invalid_weights_rejected(self):
        for value in (-1, float("nan"), True, "bad"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                analyze([], {"volume_confirmation": value})
        with self.assertRaises(ValueError):
            analyze([], {"invalid": 10})


if __name__ == "__main__":
    unittest.main()

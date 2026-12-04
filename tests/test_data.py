import math
import pytest

from liquiditylens import data, analytics


def bar(day, close, *, volume=100, hour=14):
    return dict(time=f"2026-11-{day:02}T{hour:02}:30:00Z",
                open=close, high=close+1, low=close-1, close=close, volume=volume)


def test_exact_universe():
    assert set(data.UNIVERSE) == set(
        "AAPL MSFT NVDA AMZN GOOGL META TSLA AMD AVGO JPM BAC WFC GS MS V MA "
        "NFLX PLTR CRM ORCL INTC QCOM MU COST WMT XOM CVX UBER SPY QQQ".split()
    )


@pytest.mark.parametrize("timeframe", ["1D", "1H", "15Min"])
def test_fixture_has_stable_sorted_valid_rows(timeframe):
    rows = data.get_bars("NVDA", timeframe, 85)
    assert rows == data.get_bars("nvda", timeframe.lower(), 250)[-85:]
    assert [row["time"] for row in rows] == sorted({row["time"] for row in rows})
    for row in rows:
        assert data.normalize_bar(*(row[k] for k in ("time","open","high","low","close","volume"))) == row


def test_fixture_copy_prevents_mutating_cache():
    row = data.get_bars("NVDA", limit=1)[0]
    row["volume"] = -1
    assert data.get_bars("NVDA", limit=1)[0]["volume"] > 0


@pytest.mark.parametrize("limit", [-1, 0, 2501, True, 1.5])
def test_bad_limits(limit):
    with pytest.raises(ValueError, match="limit"):
        data.get_bars("NVDA", limit=limit)


def test_reject_unknown_mode_symbol_and_timeframe():
    for arguments in (dict(symbol="NYSE"), dict(symbol="NVDA", mode="paper"),
                      dict(symbol="NVDA", timeframe="weekly")):
        with pytest.raises(ValueError):
            data.get_bars(**arguments)


def test_replay_converts_timezone_and_sorts(tmp_path, monkeypatch):
    monkeypatch.setenv("LIQUIDITYLENS_REPLAY_DIR", str(tmp_path))
    path = tmp_path / "AAPL_1D.csv"
    path.write_text(
        "time,open,high,low,close,volume\n2026-11-03T09:30:00-05:00,9,12,8,11,100\n"
        "2026-11-02T14:30:00Z,8,10,7,9,120\n", encoding="utf-8"
    )
    rows = data.get_bars("AAPL", mode="replay")
    assert [row["time"] for row in rows] == ["2026-11-02T14:30:00Z", "2026-11-03T14:30:00Z"]
    assert data.get_bars("AAPL", limit=1, mode="replay") == rows[-1:]


def test_replay_missing_never_falls_back(tmp_path, monkeypatch):
    monkeypatch.setenv("LIQUIDITYLENS_REPLAY_DIR", str(tmp_path))
    with pytest.raises(data.DataUnavailable, match="No replay"):
        data.get_bars("AAPL", mode="replay")


def test_replay_rejects_duplicates(tmp_path, monkeypatch):
    monkeypatch.setenv("LIQUIDITYLENS_REPLAY_DIR", str(tmp_path))
    (tmp_path / "AAPL_1D.csv").write_text(
        "time,open,high,low,close,volume\n" + 2 * "2026-11-02T14:30:00Z,8,10,7,9,120\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate bar timestamp"):
        data.get_bars("AAPL", mode="replay")


def test_live_requires_private_optin(monkeypatch):
    monkeypatch.delenv("LIQUIDITYLENS_ENABLE_LIVE", raising=False)
    with pytest.raises(data.DataUnavailable, match="disabled"):
        data.get_bars("AAPL", mode="live")


def test_live_fetch_enforces_iex_and_is_cached(monkeypatch):
    monkeypatch.setenv("LIQUIDITYLENS_ENABLE_LIVE", "1")
    monkeypatch.setenv("APCA_API_KEY_ID", "test-key")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "test-secret")
    calls = []
    def fake(query, headers):
        calls.append(dict(query))
        assert headers["APCA-API-KEY-ID"] == "test-key"
        return {"bars":{"AAPL":[dict(t="2026-11-03T14:30:00Z",o=9,h=12,l=8,c=11,v=100)]}}
    monkeypatch.setattr(data, "_alpaca_json", fake)
    rows = data.get_bars("AAPL", mode="live")
    assert rows[0]["close"] == 11
    assert calls[0]["feed"] == "iex"
    assert data.get_bars("AAPL", mode="live") == rows
    assert len(calls) == 1


def test_quality_excludes_duplicate_and_invalid_rows():
    result = analytics.report({"AAPL":[bar(2, 100), bar(2, 99), bar(3, 101, volume=-1)],
                               "NVDA":[]})
    q = result["quality"]
    assert q["empty_symbols"] == ["NVDA"]
    assert q["bars"] == q["duplicate_bars"] == q["invalid_bars"] == 1
    assert result["correlation"]["matrix"] == [[None, None], [None, None]]


def test_sector_uses_comparable_period_and_equal_weights():
    report = analytics.report({"AAPL":[bar(2, 100), bar(3, 110)], "NVDA":[bar(2, 50), bar(3, 49)],
                               "MSFT":[bar(1, 10), bar(2, 20)]})
    assert report["sectors"] == [dict(sector="Technology", symbols=3, observations=2, change=4)]


def test_report_risk_uses_sample_stdev():
    output = analytics.report({"AAPL":[bar(2, 100), bar(3, 110), bar(4, 110)]})["volatility"][0]
    assert output["returns"] == 2
    assert output["volatility"] == pytest.approx(math.sqrt(50*252), abs=0.0001)
    assert output["rolling_average"] == pytest.approx(320/3, abs=0.0001)


def test_price_correlation_is_not_used_for_returns():
    result = analytics.report({"AAPL":[bar(2, 100), bar(3, 110), bar(4, 110)],
                               "NVDA":[bar(2, 100), bar(3, 100), bar(4, 110)]})
    assert result["correlation"]["matrix"][0][1] == -1
    assert result["correlation"]["pair_observations"][0][1] == 2


def test_correlation_requires_same_opening_and_closing_timestamps():
    result = analytics.report({"AAPL":[bar(2, 100), bar(3, 110), bar(4, 110)],
                               "NVDA":[bar(1, 100), bar(3, 100), bar(4, 110)]})
    assert result["correlation"]["matrix"][0][1] is None
    assert result["correlation"]["pair_observations"][0][1] == 1


def test_empty_report_safe_defaults():
    assert analytics.report({})["quality"] == dict(symbols=0, bars=0, empty_symbols=[],
        duplicate_bars=0, invalid_bars=0, latest_timestamp=None, earliest_timestamp=None)


@pytest.mark.parametrize("stamp,state,close", [
    ("2026-07-09T13:30:00+00:00", "open", "16:00"),
    ("2026-11-25T14:30:00+00:00", "open", "16:00"),
    ("2026-11-26T15:00:00+00:00", "closed", None),
    ("2026-11-27T17:59:00+00:00", "open", "13:00"),
    ("2026-11-27T18:00:00+00:00", "closed", "13:00"),
    ("2029-01-02T16:00:00+00:00", "unknown", None),
])
def test_market_clock_handles_timezone_and_scheduled_closures(stamp, state, close):
    from datetime import datetime
    actual = data.market_session(datetime.fromisoformat(stamp))
    assert actual["status"] == state
    assert actual["closes_et"] == close


def test_stream_reauthenticates_and_resubscribes_after_disconnect(monkeypatch):
    import asyncio
    import json
    from websockets.asyncio import client

    monkeypatch.setenv("LIQUIDITYLENS_ENABLE_LIVE", "1")
    monkeypatch.setenv("APCA_API_KEY_ID", "test-key")
    monkeypatch.setenv("APCA_API_SECRET_KEY", "test-secret")
    connections = []
    sent = []
    original_sleep = asyncio.sleep

    class FakeConnection:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return None

        async def send(self, msg):
            sent.append(json.loads(msg)["action"])

        async def recv(self):
            return '[{"T":"success","msg":"authenticated"}]'

        async def __aiter__(self):
            if len(connections) == 1:
                raise OSError("mock transient disconnect")
            yield '[{"T":"b","S":"AAPL","t":"2026-11-03T14:30:00Z","o":9,"h":12,"l":8,"c":11,"v":100}]'

    def connect(url, **kwargs):
        connections.append(url)
        return FakeConnection()

    async def instant_sleep(seconds):
        await original_sleep(0)

    async def check():
        stream = data.stream_iex(["AAPL"], retries=2)
        try:
            symbol, quote = await anext(stream)
            assert symbol == "AAPL"
            assert quote["close"] == 11
        finally:
            await stream.aclose()

    monkeypatch.setattr(client, "connect", connect)
    monkeypatch.setattr(data.asyncio, "sleep", instant_sleep)
    asyncio.run(check())
    assert connections == ["wss://stream.data.alpaca.markets/v2/iex"] * 2
    assert sent == ["auth", "subscribe", "auth", "subscribe"]

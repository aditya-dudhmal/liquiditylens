import pytest
from fastapi.testclient import TestClient

from liquiditylens.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("LIQUIDITYLENS_PUBLIC_DEMO", "1")
    with TestClient(app) as client:
        yield client


def test_health_identifies_public_mode(client):
    assert client.get("/api/health").json()["supported_modes"] == ["synthetic"]


@pytest.mark.parametrize("path", ["/api/scanner", "/api/ticker/NVDA", "/api/analytics",
                                  "/api/analytics.csv"])
@pytest.mark.parametrize("mode", ["live", "replay"])
def test_private_feeds_blocked(client, path, mode):
    assert client.get(path, params={"mode": mode}).status_code == 403


@pytest.mark.parametrize("timeframe", ["1D", "1H", "15Min"])
def test_scanner_completeness(client, timeframe):
    response = client.get("/api/scanner", params={"timeframe": timeframe})
    assert response.status_code == 200
    result = response.json()
    assert result["data_mode"] == "synthetic"
    assert len({r["symbol"] for r in result["rows"]}) == 30
    assert all(r["price"] > 0 and r["updated_at"] for r in result["rows"])


def test_invalid_timeframe(client):
    assert client.get("/api/scanner?timeframe=bogus").status_code == 422


def test_unknown_ticker(client):
    assert client.get("/api/ticker/NOT-TRACKED").status_code == 404


def test_chart_payload(client):
    result = client.get("/api/ticker/nvda").json()
    assert result["symbol"] == "NVDA"
    assert len(result["bars"]) == 250
    assert {"trend", "patterns", "indicators"} <= result["analysis"].keys()
    assert all(x["time"] < y["time"] for x, y in zip(result["bars"], result["bars"][1:]))


def test_custom_weights(client):
    result = client.get("/api/ticker/NVDA?market_structure=80").json()
    assert result["analysis"]["weights"]["market_structure"] > 30


def test_all_zero_weights(client):
    response = client.get(
        "/api/ticker/NVDA?market_structure=0&volume=0&liquidity_sweep=0&momentum=0&trend_alignment=0"
    )
    assert response.status_code == 422


def test_sql_report(client):
    result = client.get("/api/analytics").json()
    assert result["quality"]["symbols"] == 30
    assert len(result["correlation"]["symbols"]) == 30
    assert result["sectors"]


def test_csv_includes_provenance(client):
    response = client.get("/api/analytics.csv")
    assert response.status_code == 200
    assert response.headers["content-disposition"].startswith("attachment")
    assert "synthetic,1D," in response.text


def test_simulation_only(client):
    response = client.post("/api/backtest", json={"symbol": "NVDA"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["data_mode"] == "synthetic"
    assert result["equity_curve"] and "benchmark_return" in result["metrics"]


@pytest.mark.parametrize("payload, status", [
    ({"mode": "live"}, 403), ({"initial_capital": 0}, 422),
    ({"start_date": "2026-03-01", "end_date": "2026-02-01"}, 422),
    ({"mode": "actual"}, 422), ({"secret": "no"}, 422),
])
def test_invalid_backtest(client, payload, status):
    assert client.post("/api/backtest", json=payload).status_code == status


def test_synthetic_websocket_labels_first_bar(client):
    with client.websocket_connect("/api/stream?symbol=NVDA") as socket:
        assert socket.receive_json()["data_mode"] == "synthetic"
        message = socket.receive_json()
        assert message["symbol"] == "NVDA"
        assert message["type"] == "bar"


def test_security_headers(client):
    response = client.get("/api/health")
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_partial_private_replay_reports_missing_tickers(client, monkeypatch, tmp_path):
    monkeypatch.setenv("LIQUIDITYLENS_PUBLIC_DEMO", "0")
    monkeypatch.setenv("LIQUIDITYLENS_REPLAY_DIR", str(tmp_path))
    (tmp_path / "NVDA_1D.csv").write_text(
        "time,open,high,low,close,volume\n"
        "2026-01-15T00:00:00Z,10,12,9,11,100\n"
        "2026-01-16T00:00:00Z,11,12,9,10,150\n",
        encoding="utf-8",
    )
    assert client.get("/api/health").json()["supported_modes"] == ["synthetic", "replay"]
    result = client.get("/api/scanner?mode=replay").json()
    assert len([row for row in result["rows"] if row["price"] is not None]) == 1
    quality = client.get("/api/analytics?mode=replay").json()["quality"]
    assert len(quality["empty_symbols"]) == 29
    assert client.get("/api/ticker/AAPL?mode=replay").status_code == 503

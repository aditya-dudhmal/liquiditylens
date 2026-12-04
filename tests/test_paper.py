import sqlite3

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from liquiditylens.paper import PaperStore
from liquiditylens import paper_routes


@pytest.fixture
def store(tmp_path):
    return PaperStore(tmp_path / "paper.sqlite3")


def test_capability_hash_only_at_rest(store):
    record = store.create()
    assert len(record["token"]) >= 32
    with sqlite3.connect(store.path) as conn:
        saved = conn.execute("SELECT id FROM paper_accounts").fetchone()[0]
    assert len(saved) == 64
    assert record["token"] != saved


def test_portfolio_accounts_are_isolated(store):
    a, b = (store.create()["token"] for _ in range(2))
    result = store.execute(a, "AAPL", "buy", 3, 100, "date")
    assert store.snapshot(b)["journal"] == []
    with pytest.raises(KeyError):
        store.add_note(b, result["id"], "not mine")


def test_cost_basis_and_partial_sale(store):
    token = store.create(1000)["token"]
    store.execute(token, "AAPL", "buy", 4, 100, "date", slippage_bps=0, fee_bps=0)
    store.execute(token, "AAPL", "buy", 4, 110, "date", slippage_bps=0, fee_bps=0)
    store.execute(token, "AAPL", "sell", 2, 150, "date", slippage_bps=0, fee_bps=0)
    result = store.snapshot(token, {"AAPL": 150})
    assert result["cash"] == 460
    assert result["positions"][0]["basis"] == 630
    assert result["positions"][0]["unrealized_pnl"] == 270
    assert result["journal"][0]["realized_pnl"] == 90
    assert result["realized_pnl"] == 90
    assert result["equity"] == 1360


def test_missing_mark_never_implies_zero(store):
    token = store.create()["token"]
    store.execute(token, "AAPL", "buy", 3, 100, "date")
    assert store.snapshot(token)["equity"] is None
    assert store.snapshot(token)["missing_marks"] == ["AAPL"]


def test_fees_and_slippage_are_adverse(store):
    token = store.create()["token"]
    buy = store.execute(token, "AAPL", "buy", 1, 100, "date")
    sell = store.execute(token, "AAPL", "sell", 1, 100, "date")
    assert buy["fill_price"] > 100 > sell["fill_price"]
    assert buy["fees"] > 0
    result = store.snapshot(token)
    assert result["positions"] == []
    assert result["equity"] < 10_000
    assert result["realized_pnl"] == pytest.approx(result["equity"] - 10_000)


@pytest.mark.parametrize("side,quantity,price", [
    ("buy", 20000, 100), ("sell", 10, 100), ("buy", -1, 100), ("buy", 3, float("nan")),
])
def test_rejected_orders_are_not_written(store, side, quantity, price):
    token = store.create()["token"]
    with pytest.raises(ValueError):
        store.execute(token, "AAPL", side, quantity, price, "date")
    result = store.snapshot(token)
    assert result["cash"] == 10_000
    assert result["journal"] == []


def test_clock_bounded_and_stale_order_rejected(store):
    token = store.create()["token"]
    assert store.step(token) == 0
    assert store.advance(token, 4) == 4
    with pytest.raises(RuntimeError):
        store.execute(token, "AAPL", "buy", 3, 100, "date", expected_step=0)
    for _ in range(10):
        store.advance(token, 8)
    assert store.step(token) == 59


def test_paper_api_end_to_end(store, monkeypatch):
    monkeypatch.setattr(paper_routes, "_store", lambda: store)
    monkeypatch.setattr(paper_routes, "_rate_data", paper_routes.OrderedDict())
    app = FastAPI()
    app.include_router(paper_routes.router)
    with TestClient(app) as client:
        created = client.post("/api/paper/account", json={})
        assert created.status_code == 201
        assert created.headers["cache-control"] == "no-store"
        key = created.json()["token"]
        headers = {"Authorization": f"Bearer {key}"}
        assert client.get("/api/paper/account").status_code == 401
        quote = paper_routes._mark("NVDA", 0)
        fill = client.post("/api/paper/order", headers=headers,
                           json={"symbol": "NVDA", "side": "buy", "quantity": 2})
        assert fill.status_code == 201, fill.text
        assert fill.json()["fill_price"] > quote["close"]
        order_id = fill.json()["id"]
        assert client.patch(f"/api/paper/journal/{order_id}", headers=headers,
                            json={"note": "Educational only"}).status_code == 200
        stepped = client.post("/api/paper/advance", headers=headers, json={"bars": 4})
        assert stepped.status_code == 200
        assert stepped.json()["step"] == 4
        read = client.get("/api/paper/account", headers=headers).json()
        assert read["mode"] == "synthetic"
        assert read["positions"][0]["quantity"] == 2
        assert read["journal"][0]["note"] == "Educational only"
        assert read["simulation_date"] > quote["time"]
        assert client.post("/api/paper/order", headers=headers,
                           json={"symbol": "NVDA", "side": "sell", "quantity": 2,
                                 "price": 150}).status_code == 422


def test_creation_is_rate_limited(store, monkeypatch):
    monkeypatch.setattr(paper_routes, "_store", lambda: store)
    monkeypatch.setattr(paper_routes, "_rate_data", paper_routes.OrderedDict())
    app = FastAPI()
    app.include_router(paper_routes.router)
    with TestClient(app) as client:
        responses = [client.post("/api/paper/account", json={}) for _ in range(6)]
    assert [response.status_code for response in responses] == [201] * 5 + [429]

"""Anonymous synthetic paper portfolio and trading journal, SQLite-backed.

The account token is an unguessable bearer capability. Send it only via an
authorization header, do not expose it in URLs and do not log it. All prices
passed here are obtained by the service, never from a broker or the client.
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN
import hashlib
import math
from pathlib import Path
import secrets
import sqlite3
from typing import Any, Callable, Iterator

from .data import UNIVERSE


_DOLLARS = 10_000
_SHARES = 1_000_000
_SCHEMA = """
CREATE TABLE IF NOT EXISTS paper_accounts (
  id TEXT PRIMARY KEY, opened TEXT NOT NULL, initial_cash INTEGER NOT NULL,
  cash INTEGER NOT NULL CHECK(cash >= 0),
  step INTEGER NOT NULL DEFAULT 0 CHECK(step BETWEEN 0 AND 59)
);
CREATE TABLE IF NOT EXISTS paper_holdings (
  account_id TEXT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
  symbol TEXT NOT NULL, qty INTEGER NOT NULL CHECK(qty > 0),
  basis INTEGER NOT NULL CHECK(basis >= 0), PRIMARY KEY(account_id, symbol)
);
CREATE TABLE IF NOT EXISTS paper_orders (
  id INTEGER PRIMARY KEY, account_id TEXT NOT NULL REFERENCES paper_accounts(id) ON DELETE CASCADE,
  created TEXT NOT NULL, symbol TEXT NOT NULL, side TEXT NOT NULL CHECK(side IN ('buy','sell')),
  qty INTEGER NOT NULL CHECK(qty > 0), price INTEGER NOT NULL CHECK(price > 0),
  gross INTEGER NOT NULL CHECK(gross >= 0), fees INTEGER NOT NULL CHECK(fees >= 0),
  realized INTEGER, data_time TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS paper_order_account ON paper_orders(account_id, id DESC);
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _key(token: str) -> str:
    if not isinstance(token, str) or not 32 <= len(token) <= 128:
        raise KeyError("Paper portfolio not found")
    try:
        return hashlib.sha256(token.encode("ascii")).hexdigest()
    except UnicodeError:
        raise KeyError("Paper portfolio not found") from None


def _integer(value: Any, scale: int, minimum: str, maximum: str, name: str) -> int:
    if isinstance(value, bool):
        raise ValueError(f"Invalid {name}")
    try:
        number = Decimal(str(value))
        if not number.is_finite() or not Decimal(minimum) <= number <= Decimal(maximum):
            raise ValueError(f"{name} must be between {minimum} and {maximum}")
        return int((number * scale).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))
    except (InvalidOperation, TypeError):
        raise ValueError(f"Invalid {name}") from None


class PaperStore:
    """Account storage. One SQLite transaction per mutation."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        with self._db() as conn:
            conn.executescript(_SCHEMA)
            columns = {row[1] for row in conn.execute("PRAGMA table_info(paper_accounts)")}
            if "step" not in columns:
                conn.execute("ALTER TABLE paper_accounts ADD COLUMN step INTEGER NOT NULL DEFAULT 0")

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def create(self, initial_cash: float = 10_000) -> dict[str, Any]:
        cash = _integer(initial_cash, _DOLLARS, "100", "1000000", "initial cash")
        token = secrets.token_urlsafe(32)
        opened = _now()
        with self._db() as conn:
            conn.execute("INSERT INTO paper_accounts (id,opened,initial_cash,cash) VALUES (?, ?, ?, ?)",
                         (_key(token), opened, cash, cash))
        return {"token": token, "opening_cash": cash / _DOLLARS, "opened": opened,
                "mode": "synthetic", "virtual": True, "step": 0, "max_step": 59}

    @staticmethod
    def _account(conn: sqlite3.Connection, key: str) -> sqlite3.Row:
        account = conn.execute("SELECT * FROM paper_accounts WHERE id = ?", (key,)).fetchone()
        if account is None:
            raise KeyError("Paper portfolio not found")
        return account

    def step(self, token: str) -> int:
        with self._db() as conn:
            return self._account(conn, _key(token))["step"]

    def advance(self, token: str, bars: int = 1) -> int:
        if type(bars) is not int or not 1 <= bars <= 10:
            raise ValueError("Advance by 1 to 10 bars")
        key = _key(token)
        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            account = self._account(conn, key)
            step = min(account["step"] + bars, 59)
            conn.execute("UPDATE paper_accounts SET step = ? WHERE id = ?", (step, key))
        return step

    def snapshot(self, token: str, prices: dict[str, float] | None = None, *,
                 quote: Callable[[str, int], float] | None = None) -> dict[str, Any]:
        key = _key(token)
        with self._db() as conn:
            conn.execute("BEGIN")
            account = self._account(conn, key)
            holdings = conn.execute(
                "SELECT symbol, qty, basis FROM paper_holdings WHERE account_id = ? ORDER BY symbol",
                (key,),
            ).fetchall()
            orders = conn.execute(
                """SELECT id, created, symbol, side, qty, price, gross, fees, realized, data_time, note
                FROM paper_orders WHERE account_id = ? ORDER BY id DESC LIMIT 200""", (key,),
            ).fetchall()
            realized_total = conn.execute(
                "SELECT TOTAL(realized) FROM paper_orders WHERE account_id = ?", (key,),
            ).fetchone()[0]
        market_value = 0.0
        missing_marks: list[str] = []
        positions = []
        for row in holdings:
            qty = row["qty"] / _SHARES
            basis = row["basis"] / _DOLLARS
            price = quote(row["symbol"], account["step"]) if quote else (prices or {}).get(row["symbol"])
            mark = price * qty if price is not None and math.isfinite(price) and price > 0 else None
            if mark is None:
                missing_marks.append(row["symbol"])
            else:
                market_value += mark
            positions.append({"symbol": row["symbol"], "quantity": qty, "basis": basis,
                              "marked_value": mark,
                              "unrealized_pnl": mark - basis if mark is not None else None})
        journal = [{"id": row["id"], "created": row["created"], "symbol": row["symbol"],
                    "side": row["side"], "quantity": row["qty"] / _SHARES,
                    "fill_price": row["price"] / _DOLLARS, "notional": row["gross"] / _DOLLARS,
                    "fees": row["fees"] / _DOLLARS, "data_time": row["data_time"], "note": row["note"],
                    "realized_pnl": row["realized"] / _DOLLARS if row["realized"] is not None else None}
                   for row in orders]
        cash = account["cash"] / _DOLLARS
        return {"mode": "synthetic", "virtual": True, "opened": account["opened"],
                "opening_cash": account["initial_cash"] / _DOLLARS, "cash": cash,
                "equity": cash + market_value if not missing_marks else None,
                "step": account["step"], "max_step": 59,
                "realized_pnl": realized_total / _DOLLARS, "missing_marks": missing_marks,
                "positions": positions, "journal": journal}

    def execute(self, token: str, symbol: str, side: str, quantity: float, price: float,
                data_time: str, *, slippage_bps: float = 5, fee_bps: float = 5,
                expected_step: int | None = None) -> dict[str, Any]:
        key = _key(token)
        if symbol not in UNIVERSE or side not in ("buy", "sell"):
            raise ValueError("Invalid security or side")
        qty = _integer(quantity, _SHARES, "0.000001", "1000000", "quantity")
        quoted = _integer(price, _DOLLARS, "0.0001", "1000000", "price")
        bps = _integer(slippage_bps, 100, "0", "500", "slippage")
        cost = _integer(fee_bps, 100, "0", "500", "fee")
        sign = 1 if side == "buy" else -1
        adjusted_price = Decimal(quoted) * (1 + Decimal(sign * bps) / 1_000_000)
        fill = int(adjusted_price.quantize(Decimal(1), rounding=ROUND_CEILING if sign > 0 else ROUND_FLOOR))
        if fill <= 0:
            raise ValueError("Simulated fill rounded below minimum price")
        notional = int((Decimal(qty * fill) / _SHARES).quantize(
            Decimal(1), rounding=ROUND_CEILING if sign > 0 else ROUND_FLOOR))
        fee = int((Decimal(notional * cost) / 1_000_000).quantize(Decimal(1), rounding=ROUND_CEILING))
        if notional <= 0:
            raise ValueError("Simulated notional is below minimum precision")
        with self._db() as conn:
            conn.execute("BEGIN IMMEDIATE")
            account = self._account(conn, key)
            if expected_step is not None and expected_step != account["step"]:
                raise RuntimeError("Simulation clock changed. Refresh the portfolio before retrying.")
            old = conn.execute(
                "SELECT qty, basis FROM paper_holdings WHERE account_id = ? AND symbol = ?",
                (key, symbol),
            ).fetchone()
            owned, basis = (old["qty"], old["basis"]) if old is not None else (0, 0)
            realized = None
            if side == "buy":
                cash = account["cash"] - notional - fee
                if cash < 0:
                    raise ValueError("Not enough virtual cash")
                remaining_qty, remaining_basis = owned + qty, basis + notional + fee
            else:
                if qty > owned:
                    raise ValueError("Cannot sell more shares than the portfolio holds")
                sold_basis = basis if qty == owned else (basis * qty + owned // 2) // owned
                realized = notional - fee - sold_basis
                cash = account["cash"] + notional - fee
                remaining_qty, remaining_basis = owned - qty, basis - sold_basis
            conn.execute("UPDATE paper_accounts SET cash = ? WHERE id = ?", (cash, key))
            if remaining_qty:
                conn.execute(
                    """INSERT INTO paper_holdings VALUES (?, ?, ?, ?)
                    ON CONFLICT(account_id,symbol) DO UPDATE SET qty=excluded.qty,basis=excluded.basis""",
                    (key, symbol, remaining_qty, remaining_basis),
                )
            else:
                conn.execute("DELETE FROM paper_holdings WHERE account_id=? AND symbol=?", (key, symbol))
            cursor = conn.execute(
                """INSERT INTO paper_orders
                (account_id,created,symbol,side,qty,price,gross,fees,realized,data_time)
                VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (key, _now(), symbol, side, qty, fill, notional, fee, realized, data_time),
            )
        return {"id": cursor.lastrowid, "fill_price": fill / _DOLLARS,
                "quantity": qty / _SHARES, "fees": fee / _DOLLARS,
                "cash": cash / _DOLLARS, "mode": "synthetic", "virtual": True}

    def add_note(self, token: str, order_id: int, note: str) -> None:
        key = _key(token)
        if not isinstance(note, str) or len(note) > 2000:
            raise ValueError("A plain-text journal note may contain at most 2,000 characters")
        with self._db() as conn:
            result = conn.execute(
                "UPDATE paper_orders SET note=? WHERE id=? AND account_id=?",
                (note.strip(), order_id, key),
            )
            if result.rowcount != 1:
                raise KeyError("Paper journal entry not found")

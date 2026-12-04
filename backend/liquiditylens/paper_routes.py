"""Synthetic-only anonymous portfolio endpoints; no external write or order APIs."""
from __future__ import annotations

from collections import OrderedDict, deque
from functools import lru_cache
import os
from pathlib import Path
import tempfile
from threading import Lock
import time
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from .data import get_bars
from .paper import PaperStore

router = APIRouter(prefix="/api/paper", tags=["synthetic paper trading"])
_Cash = Annotated[float, Field(ge=100, le=1_000_000, allow_inf_nan=False)]
_Qty = Annotated[float, Field(ge=0.000001, le=1_000_000, allow_inf_nan=False)]


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid")
    initial_cash: _Cash = 10_000


class Order(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(min_length=1, max_length=5)
    side: Literal["buy", "sell"]
    quantity: _Qty


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = Field(max_length=2000)


class Advance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bars: int = Field(1, ge=1, le=10)


@lru_cache(maxsize=1)
def _store() -> PaperStore:
    default = Path(tempfile.gettempdir()) / "liquiditylens-paper-v1.sqlite3"
    return PaperStore(os.getenv("LIQUIDITYLENS_PAPER_DB", str(default)))


_rate_data: OrderedDict[tuple[str, str], deque[float]] = OrderedDict()
_rate_lock = Lock()


def _rate(key: tuple[str, str], cap: int, seconds: int) -> None:
    now = time.monotonic()
    with _rate_lock:
        events = _rate_data.setdefault(key, deque())
        _rate_data.move_to_end(key)
        while len(_rate_data) > 2048:
            _rate_data.popitem(last=False)
        while events and now - events[0] >= seconds:
            events.popleft()
        if len(events) >= cap:
            raise HTTPException(429, "Too many simulation requests", headers={"Retry-After": str(seconds)})
        events.append(now)


def _token(authorization: str | None) -> str:
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.lower() == "bearer" and 32 <= len(token) <= 128 and token.isascii():
            return token
    raise HTTPException(401, "A paper portfolio bearer token is required",
                        headers={"WWW-Authenticate": "Bearer"})


def _only_private(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _mark(symbol: str, step: int) -> dict:
    return get_bars(symbol, "1D", 60, "synthetic")[step]


@router.post("/account", status_code=201)
def create_account(body: Account, request: Request, response: Response):
    _only_private(response)
    _rate(("create", request.client.host if request.client else "unknown"), 5, 60)
    _rate(("global-create", ""), 60, 600)
    return _store().create(body.initial_cash)


@router.get("/account")
def get_account(response: Response, authorization: str | None = Header(None)):
    _only_private(response)
    token = _token(authorization)
    try:
        result = _store().snapshot(token, quote=lambda symbol, step: _mark(symbol, step)["close"])
    except KeyError:
        raise HTTPException(404, "Paper portfolio not found") from None
    result["simulation_date"] = _mark("SPY", result["step"])["time"]
    return result


@router.post("/order", status_code=201)
def fill_order(body: Order, response: Response, authorization: str | None = Header(None)):
    _only_private(response)
    token = _token(authorization)
    symbol = body.symbol.upper()
    try:
        store = _store()
        step = store.step(token)
        _rate(("mutate", token), 30, 60)
        quote = _mark(symbol, step)
        return store.execute(token, symbol, body.side, body.quantity, quote["close"], quote["time"],
                             expected_step=step)
    except KeyError:
        raise HTTPException(404, "Paper portfolio or ticker not found") from None
    except ValueError as err:
        raise HTTPException(422, str(err)) from None
    except RuntimeError as err:
        raise HTTPException(409, str(err)) from None


@router.post("/advance")
def advance_clock(body: Advance, response: Response, authorization: str | None = Header(None)):
    _only_private(response)
    token = _token(authorization)
    try:
        store = _store()
        store.step(token)
        _rate(("mutate", token), 30, 60)
        step = store.advance(token, body.bars)
        return {"step": step, "max_step": 59, "simulation_date": _mark("SPY", step)["time"],
                "mode": "synthetic", "virtual": True}
    except KeyError:
        raise HTTPException(404, "Paper portfolio not found") from None


@router.patch("/journal/{order_id}")
def patch_note(order_id: int, body: Note, response: Response, authorization: str | None = Header(None)):
    _only_private(response)
    token = _token(authorization)
    try:
        store = _store()
        store.step(token)
        _rate(("mutate", token), 30, 60)
        store.add_note(token, order_id, body.note)
    except KeyError:
        raise HTTPException(404, "Paper portfolio or journal entry not found") from None
    return {"id": order_id, "updated": True}

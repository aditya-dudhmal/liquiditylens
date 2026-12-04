"""LiquidityLens REST API. The public deployment never accesses licensed data."""
import asyncio
import csv
import io
import logging
import os
from datetime import date
from functools import lru_cache
from pathlib import Path
from time import perf_counter
from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.gzip import GZipMiddleware
from pydantic import BaseModel, ConfigDict, Field

from . import analytics, backtest, data, quant
from .paper_routes import router as paper_router

logger = logging.getLogger("liquiditylens")
app = FastAPI(title="LiquidityLens", version="0.1.0", description=__doc__)
app.include_router(paper_router)
app.add_middleware(GZipMiddleware, minimum_size=1000)
Mode = Literal["synthetic", "replay", "live"]
Timeframe = Literal["1D", "1H", "15Min"]
SOURCE = {
    "synthetic": "Generated prices and volumes, not real market data",
    "replay": "User-supplied historical OHLCV, not live",
    "live": "Alpaca IEX only, not consolidated US market data",
}


def public_demo() -> bool:
    return os.getenv("LIQUIDITYLENS_PUBLIC_DEMO", "1") != "0"


def validate_mode(mode: Mode) -> None:
    if public_demo() and mode != "synthetic":
        raise HTTPException(403, "Public demo serves synthetic data only.")


def security(symbol: str) -> tuple[str, str, str]:
    symbol = symbol.upper()
    if symbol not in data.UNIVERSE:
        raise HTTPException(404, "Symbol is not part of the tracked universe.")
    name, sector = data.UNIVERSE[symbol]
    return symbol, name, sector


def bars_for(
    symbol: str, timeframe: Timeframe, mode: Mode, limit: int, *, tolerate_missing: bool = False,
) -> list:
    try:
        return data.get_bars(symbol, timeframe=timeframe, limit=limit, mode=mode)
    except (data.DataUnavailable, ValueError):
        if tolerate_missing:
            return []
        logger.warning("Data provider unavailable: mode=%s symbol=%s", mode, symbol)
        raise HTTPException(503, f"{mode.capitalize()} data is unavailable.") from None


@lru_cache(maxsize=96)
def synthetic_ticker(symbol: str, timeframe: Timeframe) -> tuple[list, dict]:
    bars = bars_for(symbol, timeframe, "synthetic", 250)
    return bars, quant.analyze(bars)


def ticker_data(
    symbol: str, timeframe: Timeframe, mode: Mode, *, tolerate_missing: bool = False,
) -> tuple[list, dict]:
    if mode == "synthetic":
        return synthetic_ticker(symbol, timeframe)
    bars = bars_for(symbol, timeframe, mode, 250, tolerate_missing=tolerate_missing)
    return bars, quant.analyze(bars) if bars else {"patterns": [], "indicators": {}, "trend": "unknown"}


def metadata(mode: Mode, timeframe: Timeframe, updated_at: str | None = None) -> dict:
    return {"data_mode": mode, "timeframe": timeframe, "source": SOURCE[mode],
            "updated_at": updated_at}


def scan(timeframe: Timeframe, mode: Mode) -> dict:
    rows = []
    for ticker, (company, sector) in data.UNIVERSE.items():
        bars, result = ticker_data(ticker, timeframe, mode, tolerate_missing=True)
        patterns = result.get("patterns", [])
        open_patterns = [p for p in patterns if p["status"] not in {"invalidated", "expired", "filled", "mitigated"}]
        recent = max(open_patterns or patterns, key=lambda p: (p["time"], p.get("score") or 0), default={})
        zone = max((p for p in patterns if p["type"] == "order_block"),
                   key=lambda p: p["time"], default={})
        price = bars[-1]["close"] if bars else None
        prior = bars[-2]["close"] if len(bars) > 1 else None
        indicators = result.get("indicators", {})
        rows.append({
            "symbol": ticker, "company": company, "sector": sector, "price": price,
            "change": (price / prior - 1) * 100 if prior and price is not None else None,
            "relative_volume": indicators.get("relative_volume"), "rsi": indicators.get("rsi"),
            "trend": result.get("trend"), "pattern": recent.get("type"),
            "direction": recent.get("direction"), "order_block_status": zone.get("status"),
            "score": recent.get("score"), "updated_at": bars[-1]["time"] if bars else None,
            "volume": bars[-1]["volume"] if bars else None,
        })
    latest = max((row["updated_at"] for row in rows if row["updated_at"]), default=None)
    if not latest:
        raise HTTPException(503, f"{mode.capitalize()} data is unavailable for this universe.")
    return {"rows": rows, **metadata(mode, timeframe, latest)}


@app.middleware("http")
async def safeguards(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    modes = ["synthetic"]
    if not public_demo():
        if os.getenv("LIQUIDITYLENS_REPLAY_DIR"):
            modes.append("replay")
        if os.getenv("LIQUIDITYLENS_ENABLE_LIVE") == "1" and (
            os.getenv("APCA_API_KEY_ID") and os.getenv("APCA_API_SECRET_KEY")
        ):
            modes.append("live")
    return {"status": "ok", "version": app.version, "supported_modes": modes,
            "universe_size": len(data.UNIVERSE), "market_session": data.market_session()}


@app.get("/api/scanner")
def scanner(timeframe: Timeframe = "1D", mode: Mode = "synthetic"):
    validate_mode(mode)
    start = perf_counter()
    result = scan(timeframe, mode)
    result["compute_ms"] = round((perf_counter() - start) * 1000, 2)
    return result


@app.get("/api/ticker/{symbol}")
def ticker(
    symbol: str, timeframe: Timeframe = "1D", mode: Mode = "synthetic",
    market_structure: float = Query(30, ge=0, le=100),
    volume: float = Query(25, ge=0, le=100),
    liquidity_sweep: float = Query(20, ge=0, le=100),
    momentum: float = Query(15, ge=0, le=100),
    trend_alignment: float = Query(10, ge=0, le=100),
):
    validate_mode(mode)
    symbol, name, sector = security(symbol)
    values = (market_structure, volume, liquidity_sweep, momentum, trend_alignment)
    if not sum(values):
        raise HTTPException(422, "At least one weight must be positive.")
    bars, analysis = ticker_data(symbol, timeframe, mode)
    if bars and values != (30, 25, 20, 15, 10):
        analysis = quant.analyze(bars, dict(zip(
            ("market_structure", "volume_confirmation", "liquidity_sweep", "momentum", "trend_alignment"),
            values, strict=True,
        )))
    return {"symbol": symbol, "company": name, "sector": sector, "bars": bars,
            "analysis": analysis, **metadata(mode, timeframe, bars[-1]["time"] if bars else None)}


def get_report(timeframe: Timeframe, mode: Mode) -> dict:
    validate_mode(mode)
    series = {sym: bars_for(sym, timeframe, mode, 250, tolerate_missing=True) for sym in data.UNIVERSE}
    if not any(series.values()):
        raise HTTPException(503, f"{mode.capitalize()} data is unavailable for this universe.")
    report = analytics.report(series, timeframe=timeframe)
    return {**report, **metadata(mode, timeframe, report["quality"]["latest_timestamp"])}


@app.get("/api/analytics")
def analytics_json(timeframe: Timeframe = "1D", mode: Mode = "synthetic"):
    return get_report(timeframe, mode)


@app.get("/api/analytics.csv")
def analytics_csv(timeframe: Timeframe = "1D", mode: Mode = "synthetic"):
    report = get_report(timeframe, mode)
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["data_mode", "timeframe", "symbol", "volatility_pct",
                     "rolling_average", "returns_pct"])
    for row in report["volatility"]:
        writer.writerow([mode, timeframe, row["symbol"], row.get("volatility"),
                         row.get("rolling_average"), row.get("returns")])
    return Response(output.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=liquiditylens-analytics.csv"})


class BacktestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = "NVDA"
    timeframe: Timeframe = "1D"
    mode: Mode = "synthetic"
    initial_capital: float = Field(10000, ge=100, le=100_000_000)
    score_threshold: float = Field(55, ge=0, le=100)
    position_size_pct: float = Field(25, ge=0.01, le=100)
    stop_loss_pct: float = Field(3, ge=0.01, lt=100)
    take_profit_pct: float = Field(6, ge=0.01, le=99)
    transaction_cost_bps: float = Field(5, ge=0, le=500)
    slippage_bps: float = Field(5, ge=0, le=500)
    direction: Literal["long", "short", "both"] = "long"
    pattern: Literal["any", "order_block", "liquidity_sweep", "fair_value_gap"] = "any"
    exit_on_opposite: bool = True
    split_pct: float = Field(70, ge=10, le=90)
    start_date: date | None = None
    end_date: date | None = None


@app.post("/api/backtest")
def run_backtest(request: BacktestRequest):
    validate_mode(request.mode)
    symbol, _, _ = security(request.symbol)
    if request.start_date and request.end_date and request.start_date > request.end_date:
        raise HTTPException(422, "Start date must be before end date.")
    bars = bars_for(symbol, request.timeframe, request.mode, 750)
    config = request.model_dump(mode="json", exclude_none=True)
    try:
        result = backtest.run_backtest(bars, config)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    return {**result, **metadata(request.mode, request.timeframe, bars[-1]["time"] if bars else None),
            "symbol": symbol}


DIST = Path(os.getenv("LIQUIDITYLENS_DIST", str(Path(__file__).resolve().parents[2] / "frontend" / "dist")))
if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    if (DIST / "favicon.svg").is_file():
        return FileResponse(DIST / "favicon.svg")
    return Response(status_code=204)


@app.get("/", include_in_schema=False)
def home():
    if (DIST / "index.html").is_file():
        return FileResponse(DIST / "index.html")
    return {"service": "LiquidityLens", "api_docs": "/docs", "frontend": "Build frontend with npm run build"}


@app.websocket("/api/stream")
async def stream(socket: WebSocket):
    """Local IEX stream or interval-paced replay of completed demonstration bars."""
    mode = socket.query_params.get("mode", "synthetic")
    timeframe = socket.query_params.get("timeframe", "1D")
    symbol = socket.query_params.get("symbol", "NVDA").upper()
    if mode not in SOURCE or timeframe not in {"1D", "1H", "15Min"} or symbol not in data.UNIVERSE:
        await socket.close(code=1008, reason="Invalid stream parameters.")
        return
    if public_demo() and mode != "synthetic":
        await socket.close(code=1008, reason="Public demo serves synthetic data only.")
        return
    await socket.accept()
    try:
        await socket.send_json({"type": "metadata", **metadata(mode, timeframe)})
        if mode == "live":
            await socket.send_json({"type": "stream_interval", "interval": "1Min"})
            async for stream_symbol, bar in data.stream_iex([symbol]):
                await socket.send_json({"type": "bar", "symbol": stream_symbol, "bar": bar,
                                        "data_mode": mode, "interval": "1Min"})
        else:
            bars = await asyncio.to_thread(bars_for, symbol, timeframe, mode, 60)
            for bar in bars:
                await socket.send_json({"type": "bar", "symbol": symbol, "bar": bar,
                                        "data_mode": mode, "interval": timeframe})
                await asyncio.sleep(0.35)
            await socket.send_json({"type": "end"})
        await socket.close()
    except WebSocketDisconnect:
        return
    except Exception:
        logger.warning("Stream unavailable: mode=%s symbol=%s", mode, symbol)
        await socket.close(code=1011, reason="Data stream unavailable.")

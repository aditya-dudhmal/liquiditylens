"""Independent synthetic/replay bars and opt-in, read-only Alpaca IEX data."""

from collections import deque
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
import asyncio
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import random
from threading import Lock
import time
from typing import AsyncIterator, TypedDict
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

UNIVERSE = {
    "AAPL": ("Apple", "Technology"), "MSFT": ("Microsoft", "Technology"),
    "NVDA": ("NVIDIA", "Technology"), "AMZN": ("Amazon", "Consumer Discretionary"),
    "GOOGL": ("Alphabet", "Communication Services"), "META": ("Meta", "Communication Services"),
    "TSLA": ("Tesla", "Consumer Discretionary"), "AMD": ("AMD", "Technology"),
    "AVGO": ("Broadcom", "Technology"), "JPM": ("JPMorgan Chase", "Financials"),
    "BAC": ("Bank of America", "Financials"), "WFC": ("Wells Fargo", "Financials"),
    "GS": ("Goldman Sachs", "Financials"), "MS": ("Morgan Stanley", "Financials"),
    "V": ("Visa", "Financials"), "MA": ("Mastercard", "Financials"),
    "NFLX": ("Netflix", "Communication Services"), "PLTR": ("Palantir", "Technology"),
    "CRM": ("Salesforce", "Technology"), "ORCL": ("Oracle", "Technology"),
    "INTC": ("Intel", "Technology"), "QCOM": ("Qualcomm", "Technology"),
    "MU": ("Micron", "Technology"), "COST": ("Costco", "Consumer Staples"),
    "WMT": ("Walmart", "Consumer Staples"), "XOM": ("Exxon Mobil", "Energy"),
    "CVX": ("Chevron", "Energy"), "UBER": ("Uber", "Industrials"),
    "SPY": ("SPDR S&P 500 ETF", "Index ETF"), "QQQ": ("Invesco QQQ Trust", "Index ETF"),
}
TIMEFRAMES = {"1D": 390, "1H": 60, "15Min": 15}
_ALIASES = {"1d": "1D", "1day": "1D", "1h": "1H", "1hour": "1H", "15m": "15Min", "15min": "15Min"}
_ALPACA_TF = {"1D": "1Day", "1H": "1Hour", "15Min": "15Min"}
_NY = ZoneInfo("America/New_York")
_FIXTURE_END = date(2026, 11, 25)
_LIMIT = 2500
_LIVE_REQUESTS: deque[float] = deque()
_LIVE_CACHE: dict[tuple, tuple[float, tuple]] = {}
_GUARD = Lock()


class DataUnavailable(RuntimeError):
    """An explicitly requested feed could not produce bars."""


class Bar(TypedDict):
    time: str
    open: float
    high: float
    low: float
    close: float
    volume: int


def normalize_timeframe(value: str) -> str:
    try:
        return _ALIASES[value.strip().lower()]
    except (AttributeError, KeyError):
        raise ValueError("Timeframe must be 1D, 1H or 15Min") from None


def normalize_bar(time_value: str, open_value, high, low, close, volume) -> Bar:
    when = datetime.fromisoformat(time_value.replace("Z", "+00:00"))
    if when.tzinfo is None:
        raise ValueError("Bar timestamp must include its timezone")
    o, h, low_value, c = (float(i) for i in (open_value, high, low, close))
    v = float(volume)
    if not all(math.isfinite(x) for x in (o, h, low_value, c, v)):
        raise ValueError("Non-finite bar")
    if low_value <= 0 or not low_value <= min(o, c) <= max(o, c) <= h or v < 0 or not v.is_integer():
        raise ValueError("Invalid OHLCV bar")
    return dict(time=when.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                open=o, high=h, low=low_value, close=c, volume=int(v))


@lru_cache(maxsize=3)
def _fixture_times(tf: str) -> tuple[str, ...]:
    sessions = []
    day = _FIXTURE_END
    while len(sessions) < _LIMIT:
        if day.weekday() < 5:
            start = datetime(day.year, day.month, day.day, 9, 30, tzinfo=_NY)
            offsets = (0,) if tf == "1D" else range(0, 390, TIMEFRAMES[tf])
            sessions.extend(tuple(start + timedelta(minutes=i) for i in offsets)[::-1])
        day -= timedelta(days=1)
    return tuple(t.astimezone(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
                 for t in reversed(sessions[:_LIMIT]))


@lru_cache(maxsize=90)
def _synthetic(symbol: str, tf: str) -> tuple[Bar, ...]:
    seed = int.from_bytes(hashlib.sha256(f"LiquidityLens-v1:{symbol}:{tf}".encode()).digest()[:8])
    rng = random.Random(seed)
    p = 45 + seed % 265
    sector_phase = int.from_bytes(hashlib.sha256(UNIVERSE[symbol][1].encode()).digest()[:2]) / 6500
    scale = {"1D": 1.0, "1H": 0.42, "15Min": 0.23}[tf]
    out = []
    for i, ts in enumerate(_fixture_times(tf)):
        shared = 0.0014 * math.sin(i / 13) + 0.0012 * math.cos(i / 25)
        sector = 0.0028 * math.sin(i / 18 + sector_phase)
        regime = (0.004 * math.sin(i / (11 + seed % 15) + seed % 5)) + 0.00030
        cycle = (i + seed % 19) % 53
        impulse = (0.017 if (i // 53) % 2 == 0 else -0.017) if cycle == 31 else 0
        is_quiet = 26 <= cycle <= 29
        move = (shared + sector + regime + rng.gauss(0, 0.006 if not is_quiet else 0.0011) + impulse) * scale
        op = p * (1 + rng.gauss(0, 0.0013) * scale)
        cl = max(2.0, op * (1 + move))
        span = (0.001 if is_quiet else 0.0038) * scale
        hi = max(op, cl) * (1 + abs(rng.gauss(span, span / 3)))
        lo = min(op, cl) * (1 - abs(rng.gauss(span, span / 3)))
        vol = (86_000 + seed % 900_000) * rng.uniform(0.55, 1.75)
        if impulse:
            vol *= 2.5
        if tf == "1D":
            vol *= 8
        out.append(dict(time=ts, open=round(op, 4), high=round(hi, 4),
                        low=round(lo, 4), close=round(cl, 4), volume=int(vol)))
        p = cl
    return tuple(out)


@lru_cache(maxsize=90)
def _load_replay(path: str, updated: int) -> tuple[Bar, ...]:
    del updated  # File modification is part of the cache key.
    values: dict[str, Bar] = {}
    try:
        with open(path, newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            required = {"time", "open", "high", "low", "close", "volume"}
            if not required.issubset(reader.fieldnames or []):
                raise ValueError("Replay CSV missing required headers")
            for i, row in enumerate(reader, start=2):
                try:
                    bar = normalize_bar(*(row[k] for k in ("time", "open", "high", "low", "close", "volume")))
                    if bar["time"] in values:
                        raise ValueError("Duplicate bar timestamp")
                    values[bar["time"]] = bar
                except (TypeError, ValueError, OverflowError) as error:
                    raise ValueError(f"Invalid bar at CSV line {i}: {error}") from error
    except OSError as error:
        raise DataUnavailable("Replay file could not be read") from error
    return tuple(values[t] for t in sorted(values))


def _replay(symbol: str, tf: str) -> tuple[Bar, ...]:
    folder = os.environ.get("LIQUIDITYLENS_REPLAY_DIR")
    if not folder:
        raise DataUnavailable("Replay unavailable; configure LIQUIDITYLENS_REPLAY_DIR")
    path = Path(folder) / f"{symbol}_{tf}.csv"
    try:
        stamp = path.stat().st_mtime_ns
    except OSError as error:
        raise DataUnavailable(f"No replay CSV supplied for {symbol} {tf}") from error
    return _load_replay(str(path), stamp)


def _alpaca_headers() -> dict[str, str]:
    if os.environ.get("LIQUIDITYLENS_ENABLE_LIVE") != "1":
        raise DataUnavailable("Private IEX market data is disabled")
    key = os.environ.get("APCA_API_KEY_ID")
    secret = os.environ.get("APCA_API_SECRET_KEY")
    if not key or not secret:
        raise DataUnavailable("Private IEX market-data credentials are not configured")
    return {"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret}


def _rate_check():
    with _GUARD:
        now = time.monotonic()
        while _LIVE_REQUESTS and now - _LIVE_REQUESTS[0] >= 60:
            _LIVE_REQUESTS.popleft()
        if len(_LIVE_REQUESTS) >= 190:
            raise DataUnavailable("Local Alpaca request budget reached")
        _LIVE_REQUESTS.append(now)


def _alpaca_json(query: dict, headers: dict[str, str]) -> dict:
    req = Request("https://data.alpaca.markets/v2/stocks/bars?" + urlencode(query), headers=headers)
    for attempt in range(3):
        _rate_check()
        try:
            with urlopen(req, timeout=8) as response:
                return json.load(response)
        except HTTPError as error:
            if error.code not in (429, 500, 502, 503, 504):
                raise DataUnavailable(f"Alpaca IEX request denied (HTTP {error.code})") from error
            try:
                delay = float(error.headers.get("Retry-After", "0"))
            except ValueError:
                delay = 0
            if delay > 5:
                raise DataUnavailable("Alpaca IEX rate limited; retry later") from error
        except (URLError, TimeoutError):
            delay = 0
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise DataUnavailable("Invalid response from Alpaca IEX") from error
        if attempt < 2:
            time.sleep(max(delay, 0.25 * 2**attempt))
    raise DataUnavailable("Alpaca IEX market data temporarily unavailable")


def _provider_bar(row: dict) -> Bar:
    return normalize_bar(*(row[k] for k in ("t", "o", "h", "l", "c", "v")))


def _live(symbol: str, tf: str, limit: int) -> tuple[Bar, ...]:
    headers = _alpaca_headers()
    key = (symbol, tf, limit, hashlib.sha256(headers["APCA-API-KEY-ID"].encode()).digest())
    with _GUARD:
        cached = _LIVE_CACHE.get(key)
        if cached and time.monotonic() - cached[0] < 30:
            return cached[1]
    lookback = max(14, math.ceil(limit * (2 if tf == "1D" else 0.45 if tf == "1H" else 0.13)))
    query = dict(symbols=symbol, timeframe=_ALPACA_TF[tf], limit=limit, feed="iex",
                 adjustment="raw", sort="desc",
                 start=(datetime.now(timezone.utc) - timedelta(days=lookback)).date().isoformat())
    result = {}
    for _ in range(10):
        response = _alpaca_json(query, headers)
        try:
            for row in (response.get("bars") or {}).get(symbol, []):
                bar = _provider_bar(row)
                result[bar["time"]] = bar
        except (AttributeError, KeyError, TypeError, ValueError) as error:
            raise DataUnavailable("Malformed OHLCV response from Alpaca IEX") from error
        token = response.get("next_page_token")
        if not token or len(result) >= limit:
            break
        query["page_token"] = token
    bars = tuple(result[t] for t in sorted(result)[-limit:])
    with _GUARD:
        if len(_LIVE_CACHE) >= 256:
            _LIVE_CACHE.pop(next(iter(_LIVE_CACHE)))
        _LIVE_CACHE[key] = (time.monotonic(), bars)
    return bars


def get_bars(symbol: str, timeframe: str = "1D", limit: int = 250, mode: str = "synthetic") -> list[Bar]:
    """Return copies of ascending UTC bars. Never substitutes another mode."""
    symbol = symbol.upper()
    if symbol not in UNIVERSE:
        raise ValueError(f"Unknown symbol: {symbol}")
    tf = normalize_timeframe(timeframe)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= _LIMIT:
        raise ValueError(f"limit must be an integer from 1 to {_LIMIT}")
    if mode == "synthetic":
        values = _synthetic(symbol, tf)
    elif mode == "replay":
        values = _replay(symbol, tf)
    elif mode == "live":
        values = _live(symbol, tf, limit)
    else:
        raise ValueError("Mode must be synthetic, replay or live")
    return [bar.copy() for bar in values[-limit:]]


async def stream_iex(symbols: list[str], retries: int = 6) -> AsyncIterator[tuple[str, Bar]]:
    """Opt-in live one-minute bars; reconnect and re-auth on transient failures."""
    headers = _alpaca_headers()
    names = list(dict.fromkeys(symbol.upper() for symbol in symbols))
    if not names or len(names) > 30 or any(name not in UNIVERSE for name in names):
        raise ValueError("Subscribe to 1–30 supported symbols")
    try:
        from websockets.asyncio.client import connect
        from websockets.exceptions import WebSocketException
    except ImportError as error:
        raise DataUnavailable("Install websockets>=14 to enable the optional stream") from error
    attempt = 0
    while attempt <= retries:
        try:
            async with connect("wss://stream.data.alpaca.markets/v2/iex", open_timeout=8) as ws:
                await ws.send(json.dumps(dict(action="auth", key=headers["APCA-API-KEY-ID"],
                                              secret=headers["APCA-API-SECRET-KEY"])))
                async with asyncio.timeout(12):
                    while True:
                        messages = json.loads(await ws.recv())
                        if any(item.get("T") == "error" for item in messages):
                            raise DataUnavailable("Alpaca denied the IEX stream connection")
                        if any(item.get("msg") == "authenticated" for item in messages):
                            break
                await ws.send(json.dumps(dict(action="subscribe", bars=names)))
                async for packet in ws:
                    for item in json.loads(packet):
                        if item.get("T") == "error":
                            raise DataUnavailable("Alpaca denied the IEX subscription")
                        if item.get("T") == "b" and item.get("S") in names:
                            attempt = 0
                            yield item["S"], _provider_bar(item)
        except (OSError, TimeoutError, WebSocketException, json.JSONDecodeError):
            pass
        attempt += 1
        if attempt <= retries:
            await asyncio.sleep(min(15, 0.6 * 2**(attempt - 1)))
    raise DataUnavailable("IEX stream disconnected; retry budget exhausted")


# Published NYSE core equities holiday calendar, not a feed or a halt monitor.
_HOLIDAYS = frozenset((
    "2026-01-01", "2026-01-19", "2026-02-16", "2026-04-03", "2026-05-25",
    "2026-06-19", "2026-07-03", "2026-09-07", "2026-11-26", "2026-12-25",
    "2027-01-01", "2027-01-18", "2027-02-15", "2027-03-26", "2027-05-31",
    "2027-06-18", "2027-07-05", "2027-09-06", "2027-11-25", "2027-12-24",
    "2028-01-17", "2028-02-21", "2028-04-14", "2028-05-29", "2028-06-19",
    "2028-07-04", "2028-09-04", "2028-11-23", "2028-12-25",
))
_EARLY_CLOSES = frozenset(("2026-11-27", "2026-12-24", "2027-11-26", "2028-07-03", "2028-11-24"))


def market_session(at: datetime | None = None) -> dict:
    """Scheduled NYSE core session at a timezone-aware time; not IEX feed status."""
    at = at if at is not None else datetime.now(timezone.utc)
    if at.utcoffset() is None:
        raise ValueError("Market session check needs a timezone-aware timestamp")
    local = at.astimezone(_NY)
    dt = local.date().isoformat()
    minute = local.hour * 60 + local.minute
    close = 13 * 60 if dt in _EARLY_CLOSES else 16 * 60
    opening = "09:30"
    closing = "13:00" if close == 13 * 60 else "16:00"
    if not 2026 <= local.year <= 2028:
        status, opening, closing = "unknown", None, None
    elif local.weekday() >= 5 or dt in _HOLIDAYS:
        status, opening, closing = "closed", None, None
    elif 9 * 60 + 30 <= minute < close:
        status = "open"
    else:
        status = "closed"
    return dict(status=status, date=dt, opens_et=opening, closes_et=closing,
                calendar="NYSE scheduled core hours")

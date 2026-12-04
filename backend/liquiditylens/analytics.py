"""SQL-backed quality, performance and risk summaries for a given analysis snapshot."""

from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import mean, stdev, correlation
import math
import sqlite3

from .data import UNIVERSE, normalize_bar, normalize_timeframe

_SCHEMA = Path(__file__).with_name("schema.sql")
_PERIODS_PER_YEAR = {"1D": 252, "1H": 252 * 7, "15Min": 252 * 26}

# LAG is evaluated before percentage returns. Explicit ROWS framing limits the
# simple moving average to up to 20 observations, not 20 calendar days.
_WINDOW = """
WITH observation AS (
  SELECT symbol, time, close,
    LAG(time) OVER ticker AS prior_time,
    LAG(close) OVER ticker AS prior_close,
    AVG(close) OVER (
      PARTITION BY symbol ORDER BY time ROWS BETWEEN 19 PRECEDING AND CURRENT ROW
    ) AS rolling_average
  FROM candles WHERE timeframe = ?
  WINDOW ticker AS (PARTITION BY symbol ORDER BY time)
)
SELECT symbol, time, prior_time, close, rolling_average,
       (100.0 * (close / NULLIF(prior_close,0) - 1.0)) AS return_pct
FROM observation ORDER BY symbol, time
"""

# Each ticker supplies at most one observation per sector. It must have printed
# on both of the universe's latest consecutive snapshot timestamps to score.
_SECTOR = """
WITH latest AS (
 SELECT DISTINCT time FROM candles WHERE timeframe = ? ORDER BY time DESC LIMIT 2
),
returns AS (
 SELECT symbol, CASE WHEN COUNT(*)=2 THEN
   100.0 * (MAX(CASE WHEN time=(SELECT MAX(time) FROM latest) THEN close END)
   / NULLIF(MAX(CASE WHEN time=(SELECT MIN(time) FROM latest) THEN close END),0) - 1.0)
 END AS change
 FROM candles WHERE timeframe = ? AND time IN (SELECT time FROM latest)
 GROUP BY symbol
)
SELECT s.sector, COUNT(*) AS symbols, AVG(r.change) AS change,
       COUNT(r.change) AS observations
FROM securities s LEFT JOIN returns r USING (symbol)
GROUP BY s.sector ORDER BY change DESC, s.sector
"""


def _finite_round(value):
    return round(value, 4) if value is not None and math.isfinite(value) else None


def report(series: dict[str, list[dict]], timeframe: str = "1D") -> dict:
    """Compute summary on validated, timestamp-aligned OHLCV. Changes are in %."""
    tf = normalize_timeframe(timeframe)
    names = list(series)
    by_symbol: dict[str, list[dict]] = {name: [] for name in names}
    invalid = duplicates = 0
    with closing(sqlite3.connect(":memory:")) as db:
        db.row_factory = sqlite3.Row
        db.executescript(_SCHEMA.read_text(encoding="utf-8"))
        sectors = {UNIVERSE.get(s, (s, "Unclassified"))[1] for s in names}
        records = []
        for name, bars in series.items():
            seen = set()
            for raw in bars:
                try:
                    bar = normalize_bar(*(raw[k] for k in ("time", "open", "high", "low", "close", "volume")))
                except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
                    invalid += 1
                    continue
                if bar["time"] in seen:
                    duplicates += 1
                    continue
                seen.add(bar["time"])
                records.append((name, tf, bar["time"], bar["open"], bar["high"],
                                bar["low"], bar["close"], bar["volume"]))
        db.executemany("INSERT INTO sectors VALUES (?)", ((sector,) for sector in sectors))
        db.executemany("INSERT INTO securities VALUES (?, ?, ?)",
                       ((name, *UNIVERSE.get(name, (name, "Unclassified"))) for name in names))
        db.executemany("INSERT INTO candles VALUES (?,?,?,?,?,?,?,?)", records)
        for row in db.execute(_WINDOW, (tf,)):
            by_symbol[row["symbol"]].append(dict(row))
        sector_rows = [dict(row) for row in db.execute(_SECTOR, (tf, tf))]
        latest = db.execute("SELECT MAX(time) FROM candles").fetchone()[0]
        earliest = db.execute("SELECT MIN(time) FROM candles").fetchone()[0]
    risk = []
    aligned = defaultdict(dict)
    for name in names:
        rows = by_symbol[name]
        returns = []
        rolling = []
        for row in rows:
            r = row["return_pct"]
            if r is not None:
                returns.append(r)
                aligned[name][(row["prior_time"], row["time"])] = r
            rolling.append(dict(time=row["time"], value=_finite_round(row["rolling_average"])))
        risk.append(dict(symbol=name,
                         volatility=_finite_round(stdev(returns) * math.sqrt(_PERIODS_PER_YEAR[tf]))
                                    if len(returns) > 1 else None,
                         rolling_average=rolling[-1]["value"] if rolling else None,
                         rolling=rolling[-60:],
                         returns=len(returns),
                         mean_return=_finite_round(mean(returns)) if returns else None,
                         min_return=_finite_round(min(returns)) if returns else None,
                         max_return=_finite_round(max(returns)) if returns else None))
    matrix = []
    overlap = []
    for left in names:
        row, counts = [], []
        for right in names:
            stamps = sorted(aligned[left].keys() & aligned[right].keys())
            counts.append(len(stamps))
            try:
                coeff = correlation([aligned[left][key] for key in stamps],
                                    [aligned[right][key] for key in stamps])
            except (ArithmeticError, ValueError):
                coeff = None
            row.append(_finite_round(coeff))
        matrix.append(row)
        overlap.append(counts)
    for record in sector_rows:
        record["change"] = _finite_round(record["change"])
    ranked = [r for r in sector_rows if r["change"] is not None and r["sector"] != "Index ETF"]
    leader = f" {ranked[0]['sector']} led covered sectors ({ranked[0]['change']:+.2f}%)." if ranked else ""
    return dict(sectors=sector_rows,
                correlation=dict(symbols=names, matrix=matrix, pair_observations=overlap),
                volatility=risk, quality=dict(symbols=len(names), bars=len(records),
                  empty_symbols=[name for name in names if not by_symbol[name]],
                  duplicate_bars=duplicates, invalid_bars=invalid,
                  latest_timestamp=latest, earliest_timestamp=earliest),
                summary=f"Analyzed {len(records):,} valid bars for {len(names)} monitored symbols.{leader}")

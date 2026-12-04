PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS sectors (
  name TEXT PRIMARY KEY
);
CREATE TABLE IF NOT EXISTS securities (
  symbol TEXT PRIMARY KEY,
  company TEXT NOT NULL,
  sector TEXT NOT NULL REFERENCES sectors(name)
);
CREATE TABLE IF NOT EXISTS candles (
  symbol TEXT NOT NULL REFERENCES securities(symbol),
  timeframe TEXT NOT NULL CHECK(timeframe IN ('1D','1H','15Min')),
  time TEXT NOT NULL,
  open REAL NOT NULL,
  high REAL NOT NULL,
  low REAL NOT NULL CHECK(low > 0),
  close REAL NOT NULL,
  volume INTEGER NOT NULL CHECK(volume >= 0),
  PRIMARY KEY (symbol, timeframe, time),
  CHECK(high >= open AND high >= close AND low <= open AND low <= close)
);
CREATE INDEX IF NOT EXISTS candles_by_time ON candles(timeframe, time, symbol);
PRAGMA user_version = 1;

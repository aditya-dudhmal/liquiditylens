# Verification log

Verified locally on December 3, 2026 (US Central):

- Python: 125 tests, four subtests, 91% measured statement coverage.
- Ruff: no violations. One upstream FastAPI/Starlette TestClient deprecation warning was observed; it did not fail tests.
- TypeScript frontend: six passing unit tests and a successful production build.
- Chromium smoke: verified dashboard, chart timeframes/zoom/pan, scanner search, signal explanations and custom weights, heatmap, analytics CSV, backtest results, virtual orders, journal update, and 390px mobile navigation against the actual local FastAPI service. No uncaught browser JS errors were observed in that run.
- Request sample using a local FastAPI test client, synthetic fixtures, single run: scanner 1,011 ms first request and 4 ms cached, SQL analytics 211 ms, NVDA backtest 88 ms. Payload sizes after HTTP content decoding were roughly 10 KB, 104 KB and 70 KB, respectively. These are not load tests or hosted latency guarantees.

Not verified: real credentialed Alpaca access, full exchange calendar outside the implemented years, Docker runtime on the local test computer or public cloud deployment. The demo uses fictional data, and its strategy results do not validate returns on real securities.

# LiquidityLens frontend

- `npm ci` installs frontend dependencies.
- `npm run dev` starts Vite and proxies same-origin API calls to `http://127.0.0.1:8000`.
- `npm run build` type-checks and emits `dist/` for FastAPI to serve.
- `npm test` runs deterministic unit checks (Node.js 24).
- `npx playwright install chromium` provisions a browser for the integration test. With the built app and API running, use `npm run test:browser`. The tests interact with the real API and create a synthetic paper portfolio; use a local test server rather than a production account.

Optional test environment variables: `LIQUIDITYLENS_URL` sets the test origin, `CHROMIUM_PATH` uses an existing browser binary, and `LIQUIDITYLENS_SCREENSHOT` writes a full-page overview image. `VITE_DEV_API` changes the development proxy target. Keep production browser requests same-origin to avoid cross-origin exposure of portfolio session tokens.

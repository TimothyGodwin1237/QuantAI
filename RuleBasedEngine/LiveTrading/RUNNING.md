# Live Trading desk — PAPER ONLY

## Run

The three services must be running in separate terminals. Ports are fixed and fail when occupied; they never silently select another port.

Rule service (existing A5 implementation):

```powershell
cd D:\QuantAI\RuleBasedEngine\RuleBasedEngineAPI
.\.venv\Scripts\python.exe -B run.py
```

Paper service:

```powershell
cd D:\QuantAI\RuleBasedEngine\LiveTrading\LiveTradingAPI
# First installation only:
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
# Every start:
.\.venv\Scripts\python.exe -B run.py
```

Dashboard:

```powershell
cd D:\QuantAI\RuleBasedEngine\LiveTrading\LiveTradingUI
npm install
npm run dev
```

- UI: http://127.0.0.1:3007
- Paper API/docs: http://127.0.0.1:3008/docs
- Rule API: http://127.0.0.1:3006

Services were launched during implementation; refresh the UI if they are already running instead of launching duplicate instances. Current process receipts/logs are in LiveTradingAPI/runtime (ignored by Git).

## Daily use

1. Before09:15IST, start the services. Fetch instruments (or let Start fetch automatically).
2. Check live data verifies expiry/chain/Greeks/quote access without creating a signal or trade.
3. Start paper engine enables scanning. Before09:00 it waits; from09:00 it prepares; from09:15 it processes completed regular-session minutes.
4. Fresh prior sessions are fetched through Dhan's intraday REST API for indicator warm-up. The collector's historical DB is not assumed current. The shared rule API rejects future/incomplete input minutes and uses its existing completed-HTF/A5 logic.
5. Rule configuration revision and paper settings are frozen for the session. Settings edits apply to the next new session. Session restart reuses the stored snapshot and cursor, not the current active form.
6. CALL, PUT and NO TRADE are stored together in `decision_logs`, with detailed linked `decision_reasons`. CALL/PUT also retain the directional trade-link ledger. Inspect the **Decision Log** tab for both direction checks, missing criteria, observed values, frozen requirements, option screening, quote/risk checks and paper exits. Rows are idempotent per session/time/kind; repeated polling does not duplicate a decision. Data guards and evaluation failures are explicitly labeled as blocked entries where rules were not evaluated.
7. Nearest available expiry, then strikes within `max_strike_distance_points` of NIFTY (default100 index points), then valid signed delta magnitude0.40–0.60. Sort qualifying contracts nearest first, examine at most5. No distant fallback if nearby contracts fail. These are selection settings, not proven profitability criteria.
8. Full option feed supplies bid/ask/depth; REST quote is a fallback. Entry requires fresh receipt AND last trade, valid spread≤₹0.50, enough bid/ask quantity, positive IV/finite Greeks, fresh Greek snapshot, configured risk/capital/window limits, and no open paper position.
9. One lot by default; actual lot size is read from today's instrument master. Default TP₹10 and SL₹5 per unit, adverse slippage₹0.05, maximum hold5minutes, ₹500 planned risk budget, ₹50,000 initial paper capital. No minimum daily signal quota.
10. Paper buy assumes ask plus adverse slippage rounded to tick. Paper exit assumes bid minus slippage; stop gaps lose the actual observed amount rather than pretending the stop filled exactly. Exit requires fresh bid/depth. Target/stop/horizon/session exits are simulated only.
11. Pause entries keeps position monitoring and data collection active. Close paper position requests an exit at the next eligible quote. If quotes are missing, the position stays open with a warning: no fake closing price.
12. On disconnect, new entries wait for fresh feed and repaired completed candles. No historical catch-up trades are taken. Restart recovers open positions but requires Start again to arm new entries. It cannot reconstruct fills during downtime.

Regular weekdays only; holidays result in no fresh session candles and no entries. Special/Muhurat sessions are intentionally unsupported. This is a supervised paper research service: server outage/disconnection is not equivalent to an exchange-held stop.

## Credentials and HTTP safety

- Backend reads datasetCollectorAPI/.env and optional LiveTradingAPI/.env/environment overrides.
- Uses DHAN_CLIENT_ID + DHAN_PIN + DHAN_TOTP_SECRET, or DHAN_ACCESS_TOKEN. No secrets are copied to React or stored in live_trading.
- TOTP is generated locally using the standard algorithm, with one fresh-slot retry on Invalid TOTP and a rejected-auth cooldown. Keep the system clock synchronized; token/PIN/TOTP errors must be fixed, not bypassed.
- No Dhan Python SDK. HTTP is direct httpx; live data is raw Dhan WebSocket binary decoding.
- Broker transport permits ONLY instrument, expiry, option-chain, market-quote and intraday-candle endpoints. Order placement/modification/cancellation/position conversion endpoints are prohibited. There is no execution toggle.
- Instrument CSV redirects are restricted to Dhan's documented images host / Dhan S3 path and receive no broker credentials.

## Database

Startup creates live_trading if absent using collector DB server credentials, then creates this service's own tables. No writes to trading_market_data candle tables.

- instrument_fetches: incremental id, IST date, isFetched, fetched_at, row_count and SHA256.
- instruments: fetch_id foreign key, normalized contract fields plus the entire original CSV row in raw JSON. ALL downloaded NSE_FNO rows retained. Tick size is converted from paise to rupees, raw value preserved.
- paper_sessions: immutable daily rule/risk snapshots and restart cursor/cooldown state.
- engine_settings: next-session paper settings.
- market_candles / market_ticks: completed NIFTY candles and decoded subscribed market packets (tick writes batched).
- decision_logs: unified CALL/PUT/NO TRADE audit with status, failed step, summary, full original response, config provenance and optional directional signal FK.
- decision_reasons: linked ordered PASS/FAIL/INFO/SKIPPED records, side, explanation, actual values and required criteria; appended through the paper lifecycle.
- directional_signals: CALL/PUT trade linkage retained for backward compatibility; this is no longer the complete decision log.
- option_snapshots: chain and entry/exit quotes, plus explicitly labelled read-only connectivity probes.
- paper_trades: open/closed paper positions, entry/exit receipts and charge breakdown; unique signal and at most one open trade.
- service_events: safe lifecycle/errors; no authentication payloads or tokens.

Instrument snapshot rows and isFetched=true commit atomically. Retrying a completed day reuses it. A singleton DB ownership lock prevents two services from processing the same paper account.

## Endpoints

Rule API3006:
- GET /api/signals/config — active config + existing engine's required warm-up sessions.
- POST /api/signals/evaluate — frozen config_id/config_version, as_of, completed minute candles, active_until. Uses the same prepare/generate_prepared passes as generate(), returns decision/state/config hash plus diagnostic checks from the shared conditions function. No outcome scoring or persistence in the rule service.

Live API3008:
- GET /api/health, /api/status, /api/settings
- PUT /api/settings (next new session)
- POST /api/start, /api/pause, /api/paper/close
- POST /api/instruments/fetch, /api/data/check
- GET /api/instruments/fetches, /api/instruments?fetch_id=1
- GET /api/candles, /api/signals, /api/trades, /api/events
- GET /api/decisions — paginated audit with signal/status/stage, IST start/end dates, reason search, matching counts.
- GET /api/decisions/{id} — ordered reasons, original response, frozen session snapshot and any linked paper trade.
- GET /api/signals/{id}/snapshots

The additive schema migration runs automatically at startup. Existing CALL/PUT records are imported once without changing their IDs or trade links, with a legacy-diagnostics notice. Earlier NO TRADE decisions were not persisted and cannot be recovered. New decision-log WebSocket notifications refresh the page and any open detail view. Startup/authentication/warm-up failures remain in the Activity service log; evaluated and blocked per-candle decisions appear in Decision Log. Neither page claims a record was saved while the database is unavailable.

### Option diagnostics for every decision

New CALL, PUT and NO TRADE decisions all queue a read-only option audit. Inspect it in **Decision Log → Inspect reasons → Recorded option chain & premiums**. The flow records expiry lookup, the full selected-expiry CE/PE chain, nearby instrument screening, batched REST premiums, provider Greeks, freshness/spread/depth checks, hypothetical TP/SL, costs, capital and risk, then the final entry gate. Both hypothetical directions are labelled separately from the actual rule output.

The new `decision_option_snapshots` table links timestamped raw broker responses to `decision_logs`; ordered check details remain in `decision_reasons`. Startup creates the table/index additively. GET `/api/decisions/{id}/option-snapshots` reads saved responses only; opening the dialog does not request new broker data or execute anything. Large snapshot bodies load on demand.

NO TRADE always remains NO TRADE and cannot enter a paper position, even when a hypothetical option passes every check. CALL/PUT retain their existing guarded execution path. Diagnostics do not subscribe options, reserve funds, change cooldowns or create trades. Up to five metadata-matched nearby contracts per side are quoted in one batch; weak Greeks remain visible rather than hiding their premiums. Existing broker rate limiting applies. Collection runs separately from polling/exit monitoring and is serialized to bound simultaneous requests.

Missing data produces failed/skipped steps, never invented premiums or a passing entry. Interrupted collection is marked INTERRUPTED after restart; missing historical snapshots are not recreated using later prices. Old decisions remain unchanged and display that option diagnostics were not recorded. All snapshots show actual collection time, which may be later than the rule decision; they are observations, not historical fills. Data collection requires the backend to be running with valid Dhan data access. New regular-session decisions are collected prospectively.

### Near-ATM contract selection

`max_strike_distance_points` is editable in Settings and saved for the next new session. The current chain's valid underlying price defines the selection window; only older responses lacking that field may use the signal close. An explicitly invalid underlying value blocks selection. NIFTY instrument, expiry, option side and strike/security-ID mappings must agree. The distance window is applied before Greek checks and enforced again at readiness, alongside exact quote/security-ID matching. No eligible nearby contract means skip, never jump to a distant strike. Default100 means100 NIFTY index points, not a ₹100 option-premium ceiling. Premiums remain the selected contract's actual ask plus the configured adverse slippage; lot quantity and costs are unchanged.

Existing settings JSON gains the new default without replacing saved values. Original session/decision snapshots stay immutable. Legacy session snapshots lacking the new guard use its100-point default prospectively, and effective session settings are shown in UI. Each new screening/readiness record includes selection policy `near_atm_v2`, its reference price/source and distance limit. Historical diagnostics remain historical; they are not rewritten to appear to have passed the new guard.

### Timestamp source handling

WebSocket LTT and historical chart timestamps are different encodings. Paired live NIFTY option REST/Full-feed observations on 16 November2026 confirmed that feed LTT integers encode IST wall-clock calendar components on a Unix-shaped axis. Only feed LTT is interpreted in IST before conversion to UTC. REST `last_trade_time` is parsed as an IST date/time string. Historical chart Unix timestamps retain their existing UTC decoding. These are fixed source-specific conversions; the system never tries multiple timezones and picks whichever makes a quote fresh.

New quotes retain `trade_at_raw`, `trade_time_encoding`, normalized `trade_at`, reception time, and any parsing error. Invalid/zero/1980 sentinel timestamps become unavailable rather than fabricated trade dates. Readiness reports retain measured reception/trade ages; the Inspect reasons flow shows these values and the unchanged 0–5 second default requirement. Old decision evidence is not rewritten.

If the selected contract's Full-feed timestamp is absent, stale or invalid, the system requests a REST quote for that same contract and preserves the rejected feed quote. REST receipt time is measured after the response, with request time saved separately. For a timestamp less than or equal to one second ahead of the local clock, entry processing may wait for it to become non-future, then re-run strict checks. Negative ages are never accepted or clamped to zero. Larger clock discrepancies fail closed. Keep Windows automatic date/time and time synchronization enabled; the code does not change OS clock settings. No real broker orders are enabled.
- WS /ws/live — initial snapshot, status, ticks, candles, decisions, readiness and paper trade updates. Browser subscriptions do not place orders.

## Limits and evidence

The existing A5 strategy was user-selected after failed historical research gates; this implementation does not establish80% precision or profitability. Live paper results must be collected prospectively.

Greeks are Dhan estimates. IV is treated as the provider's percent value, vega per1percentage-point IV move. No minute-theta-decay estimate is fabricated because the referenced field documentation does not specify its time convention. Delta scenarios hold other inputs fixed and are not forecasts.

Spread/depth are snapshots, not guaranteed fills or queue simulation. Entry/exit assumptions and settings are recorded. Fees are explicit configurable estimates: ₹20/order, user-supplied exchange rate0.0495%, SEBI0.0001%, GST18%, buy stamp0.003%, sell STT0.15% (postApril2026). Verify the exchange/broker schedule before interpreting net results; no exact contract-note claim. Paper balance does not include open-position mark-to-market; realised net P&L uses closed trades.

Ledger UI shows latest200signals/trades with its sample count labelled. API limits can be increased up to2000; full history remains in the database. Raw tick logs can grow substantially; no automatic destructive retention is implemented.

## Validation

```powershell
# Paper service
cd D:\QuantAI\RuleBasedEngine\LiveTrading\LiveTradingAPI
.\.venv\Scripts\python.exe -B -m pytest tests -q

# Shared rule service, including causal HTTP adapter tests
cd D:\QuantAI\RuleBasedEngine\RuleBasedEngineAPI
.\.venv\Scripts\python.exe -B -m pytest tests -q

# Dashboard
cd D:\QuantAI\RuleBasedEngine\LiveTrading\LiveTradingUI
npm test -- --reporter=dot
npm run build
npx playwright test
```

Browser smoke test requires running services and actual completed candles already collected; it never fabricates market results. Unit/integration tests use clearly isolated synthetic fixtures in SQLite, never fake rows in the production database.

Official references: https://dhanhq.co/docs/v2/authentication/ ; https://dhanhq.co/docs/v2/instruments/ ; https://dhanhq.co/docs/v2/option-chain/ ; https://dhanhq.co/docs/v2/market-quote/ ; https://dhanhq.co/docs/v2/live-market-feed/ ; https://dhanhq.co/docs/v2/historical-data/ ; https://dhan.co/support/platforms/dhanhq-api/how-should-i-interpret-the-tick-size-value-from-the-scrip-master/ .

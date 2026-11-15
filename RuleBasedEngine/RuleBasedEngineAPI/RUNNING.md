# Rule-Based Engine: V2 / A5 only

V2/A5 is now the sole supported runtime strategy, selected by user request.
This cleanup does not establish statistical superiority or live readiness.
The audited historical results remain unchanged: validation 47.11%, later
historical evaluation 51.80%. Existing historical study files are preserved.

## Start API (port 3006)

```powershell
cd D:\QuantAI\RuleBasedEngine\RuleBasedEngineAPI
.\.venv\Scripts\Activate.ps1
python.exe -B run.py
```

For a new environment, create `.venv` and install `requirements.lock.txt` first.
Use one API worker. If port 3006 is occupied, stop the previous instance first;
the launcher deliberately does not fall back to another port.

## Start UI (port 3005)

```powershell
cd D:\QuantAI\RuleBasedEngine\RuleBasedEngineUI
npm ci
npm run dev
```

Open http://127.0.0.1:3005. V2/A5 configurations only are selectable.
Fetch Config loads the active database revision into the local JSON cache.
Save, Activate and Fetch remain separate actions. Backtests freeze a selected
saved revision and stream results through WebSocket with speed/pause/reset.
Charts, per-trade option dialog and overall premium calculator are preserved.

## Strategy

Default entry 1m, completed higher timeframe 5m, horizon 5m, EMA 9/21,
ADX 14 above 25, EMA pullback recovery, ATR 14 extension cap 0.75.
All five A5 filters are required. Periods, thresholds, independent entry/higher
timeframes and horizon are configurable. Overlap control remains configurable.
Signals and outcomes use the same shared engine in live monitoring and replay.
The service reads existing market candles and never places orders.

## Legacy transition

Startup creates an active `NIFTY V2 / A5` configuration if the active revision
is unsupported. Existing compatible V2 profiles get additive cleaned revisions.
Old V1 rows/revisions and historical experiment outputs are retained unchanged
for provenance; they are hidden from selectable runtime configurations.
V1 submissions and disabled A5 filters are rejected, never silently reinterpreted.
Old caches must be fetched again; ordinary replay results remain process memory.
The A0-A5 experiment launcher, V1 comparison routes and old breakout modes have
been removed from the active application. Pre-cleanup source/tests are retained
under `runtime/v2_only_cleanup_20261115T153323Z` solely as an audit archive.

## Tests

```powershell
# In RuleBasedEngineAPI
.\.venv\Scripts\python.exe -B -m pytest tests -q
# In RuleBasedEngineUI
npm test
npm run build
npx playwright test tests/browser/v2.spec.ts tests/browser/workflow.spec.ts tests/browser/premium.spec.ts
```

Independent read-only A5 equivalence verification (choose a new output path):

```powershell
.\.venv\Scripts\python.exe -B -m app.verify_v2 runtime/ablations/0c2d35d1-be0c-4691-9658-5c926cc4629b --phase final --output runtime/a5_parity_new.json
```

The verifier checks the original audit and prediction hashes, regenerates A5
from database candles, compares every prediction/indicator/reason/outcome, and
checks exact target timestamps, direction outcomes and overlap independently.
It never changes original reports or reselects a strategy using final results.
Historical data has been inspected previously; it is not a blind future test.

# Rule-Based Engine V2 — completed A0–A5 comparison

**Historical research only. No automatic strategy promotion. Directional accuracy does not establish option profitability.**

Comparison `0c2d35d1-be0c-4691-9658-5c926cc4629b`. Independent audit passed. No2026OHLC was requested in this comparison. Historical2023–2025 data has already been inspected in this project and is not a genuinely blind future holdout.

## Audit and implementation

- V1 remains selectable with its original EMA/ADX/previous-candle and optional range breakout rules.525decisions/100signals matched the pre-upgrade implementation exactly on January2–10,2024.
- No confirmed index aggregation, target offset, incomplete-candle or future-price matching bug was found in the preserved V1 path. Its weak performance is empirical, not resolved by assuming every loss was a timing bug.
- New V2 features: independent entry/higher timeframes, completed-session backward HTF alignment, alternative EMA pullback/recovery entry and independently enabled Wilder ATR distance cap. No ML and no additional indicators.
- Confirmed new implementation bug caught by tests: matching identical UTC/IST option timestamps using timezone-sensitive index equality incorrectly rejected valid paths. Normalizing decision and target timestamps toUTC fixed it before the historical comparison.
- ATR matches TA-Lib0.6.8 exactly. Legacy EMA first-price and ADX first-DM seed conventions differ initially from TA-Lib, then converge; reference tests preserve V1 and audit this difference. Gaps reset warmup. No library was added to the runtime indicator path.
- Migration003 creates new ablation summary/detail tables only. Existing market candles, old result tables and immutable config revisions are preserved. V2 fields use existing config JSON with V1-preserving defaults. Ordinary replay remains memory-only; ablation results persist.
- Existing Fetch/Save/Activate semantics are preserved. All comparisons pin a database configuration revision and explicit option assumptions. Later edits cannot alter results. V2 is available in the same live/backtest generator; no orders are placed.

## Frozen protocol

| Phase | Start | End | Observed sessions |
| --- | --- | --- | ---: |
| final | 2025-05-29 | 2025-12-31 | 442 |
| validation | 2024-10-21 | 2025-05-28 | 147 |
| development | 2023-01-02 | 2024-10-18 | 148 |

A0: original breakout at1m. A1:+completed5m trend. A2:pullback replaces breakout. A3:+ATR0.75cap. A4:higher trend+pullback. A5:higher trend+pullback+ATR. ProductionV1 is the saved base profile at its original timeframe. AllA0–A5 use the same5minute target, EMA9/21,ADX14>25, source input, overlap rule and option assumptions. Full configurations are in protocol.json.

Prediction time is the completion of the entry candle. Target is completion+horizon; score uses the exact minute close completing at that target. Unchanged is incorrect; missing path/target unavailable; NO TRADE excluded from directional precision. No future high/low is used to generate signals.

Frozen validation choice: **A0**. No candidate satisfies predeclared evidence requirements; retain V1.

Selection used only development/validation; it requires200evaluated and50per side on validation,0.5signals/session, stable improvements across three validation subdivisions, positive lower paired-day95%precision difference and adequately supported non-deteriorating option expectancy. The final period was loaded only after frozen_selection.json was written. No final retuning occurred.

## Directional results by chronological phase

### final

| Variant | CALL / PUT | NO TRADE | Correct / incorrect | Precision | CALL precision | PUT precision | Coverage | Signals/session | Wilson95 | Day-bootstrap95 | Δprecision vsA0 paired95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| A0 | 1517 / 1499 | 52484 | 1450 / 1566 | 48.08% | 48.38% | 47.77% | 5.43% | 20.38 | 46.30 to 49.86% | 46.34 to 49.71% | N/A |
| A1 | 1126 / 1093 | 53281 | 1092 / 1127 | 49.21% | 48.85% | 49.59% | 4.00% | 14.99 | 47.13 to 51.29% | 47.28 to 51.15% | -0.10 to 2.30% |
| A2 | 1018 / 1074 | 53408 | 1043 / 1049 | 49.86% | 50.88% | 48.88% | 3.77% | 14.14 | 47.72 to 52.00% | 48.03 to 51.81% | -0.01 to 3.63% |
| A3 | 568 / 556 | 54376 | 564 / 560 | 50.18% | 50.35% | 50.00% | 2.03% | 7.59 | 47.26 to 53.10% | 47.29 to 53.35% | -0.24 to 4.33% |
| A4 | 815 / 807 | 53878 | 818 / 804 | 50.43% | 50.18% | 50.68% | 2.92% | 10.96 | 48.00 to 52.86% | 48.30 to 52.61% | 0.11 to 4.59% |
| A5 | 685 / 647 | 54168 | 690 / 642 | 51.80% | 52.70% | 50.85% | 2.40% | 9.00 | 49.12 to 54.48% | 49.37 to 54.29% | 1.19 to 6.28% |
| production_v1 | 733 / 652 | 9715 | 669 / 716 | 48.30% | 50.75% | 45.55% | 12.48% | 9.36 | 45.68 to 50.94% | 45.79 to 50.88% | N/A |

Chronological validation subdivisions and month/hour/regime breakdowns are included in the API/JSON metrics. Descriptive regime definitions: session absolute net move/range>=0.5 trending, otherwise sideways; range/open>=1.5% high volatility. Regimes are assigned afterward for analysis and never enter decisions.

### validation

| Variant | CALL / PUT | NO TRADE | Correct / incorrect | Precision | CALL precision | PUT precision | Coverage | Signals/session | Wilson95 | Day-bootstrap95 | Δprecision vsA0 paired95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| A0 | 1469 / 1485 | 52171 | 1420 / 1534 | 48.07% | 49.29% | 46.87% | 5.36% | 20.10 | 46.27 to 49.87% | 46.18 to 49.73% | N/A |
| A1 | 1102 / 1092 | 52931 | 1075 / 1119 | 49.00% | 51.09% | 46.89% | 3.98% | 14.93 | 46.91 to 51.09% | 46.96 to 50.96% | -0.08 to 1.89% |
| A2 | 1007 / 1027 | 53091 | 955 / 1079 | 46.95% | 48.46% | 45.47% | 3.69% | 13.84 | 44.79 to 49.12% | 44.86 to 48.90% | -2.93 to 0.73% |
| A3 | 532 / 545 | 54048 | 531 / 546 | 49.30% | 51.88% | 46.79% | 1.95% | 7.33 | 46.33 to 52.29% | 46.33 to 52.03% | -1.17 to 3.40% |
| A4 | 803 / 818 | 53504 | 768 / 853 | 47.38% | 50.06% | 44.74% | 2.94% | 11.03 | 44.96 to 49.81% | 45.16 to 49.71% | -2.88 to 1.44% |
| A5 | 667 / 664 | 53794 | 627 / 704 | 47.11% | 49.33% | 44.88% | 2.41% | 9.05 | 44.44 to 49.79% | 44.63 to 49.57% | -3.47 to 1.51% |
| production_v1 | 751 / 684 | 9590 | 717 / 718 | 49.97% | 52.20% | 47.51% | 13.02% | 9.76 | 47.38 to 52.55% | 47.62 to 52.24% | N/A |

Chronological validation subdivisions and month/hour/regime breakdowns are included in the API/JSON metrics. Descriptive regime definitions: session absolute net move/range>=0.5 trending, otherwise sideways; range/open>=1.5% high volatility. Regimes are assigned afterward for analysis and never enter decisions.

### development

| Variant | CALL / PUT | NO TRADE | Correct / incorrect | Precision | CALL precision | PUT precision | Coverage | Signals/session | Wilson95 | Day-bootstrap95 | Δprecision vsA0 paired95 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- | --- |
| A0 | 4429 / 4126 | 157195 | 3996 / 4559 | 46.71% | 46.58% | 46.85% | 5.16% | 19.36 | 45.65 to 47.77% | 45.70 to 47.80% | N/A |
| A1 | 3415 / 2998 | 159337 | 3016 / 3397 | 47.03% | 46.73% | 47.36% | 3.87% | 14.51 | 45.81 to 48.25% | 45.75 to 48.32% | -0.39 to 1.01% |
| A2 | 3123 / 2814 | 159813 | 2894 / 3043 | 48.75% | 48.61% | 48.90% | 3.58% | 13.43 | 47.47 to 50.02% | 47.44 to 49.96% | 0.95 to 3.16% |
| A3 | 1672 / 1499 | 162579 | 1521 / 1650 | 47.97% | 48.50% | 47.36% | 1.91% | 7.17 | 46.23 to 49.71% | 46.32 to 49.58% | -0.12 to 2.67% |
| A4 | 2589 / 2115 | 161046 | 2302 / 2402 | 48.94% | 48.71% | 49.22% | 2.84% | 10.64 | 47.51 to 50.37% | 47.53 to 50.33% | 0.84 to 3.53% |
| A5 | 2125 / 1737 | 161888 | 1890 / 1972 | 48.94% | 48.85% | 49.05% | 2.33% | 8.74 | 47.36 to 50.52% | 47.33 to 50.38% | 0.67 to 3.56% |
| production_v1 | 2236 / 1924 | 28990 | 2001 / 2159 | 48.10% | 47.67% | 48.60% | 12.55% | 9.41 | 46.59 to 49.62% | 46.62 to 49.55% | N/A |

Chronological validation subdivisions and month/hour/regime breakdowns are included in the API/JSON metrics. Descriptive regime definitions: session absolute net move/range>=0.5 trending, otherwise sideways; range/open>=1.5% high volatility. Regimes are assigned afterward for analysis and never enter decisions.

## Option fixed-horizon estimates

One configured lot at a time under the same prediction-overlap setting. ATM ties round upward. Nearest weekly expiry must be observed at the last closed minute. Entry is next minute open plus0.5point slippage and0.5point half-spread; exit is the minute close completing at the target minus those frictions. No TP/SL or trailing system was added.

Dates and expiry schedules are explicit and configurable. Default fees cover October2024onward and lot rules cover May2024onward; earlier unsupported trades are unavailable. No bid/ask observations exist. These are partial, assumption-dependent historical estimates, not executable fills or a claim about the unobserved trades. Full date/rate sources are preserved in every snapshot.

| Phase | Variant | Trades / unavailable | Wins / losses | Gross profit | Gross loss | Fees | Net P&L | Expectancy | Profit factor | Max drawdown |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| final | A0 | 2983 / 33 | 799 / 2184 | 466,005.75 | -943,123.75 | 178,713.57 | -655,831.57 | -219.86 | 0.39 | 655,831.57 |
| final | A1 | 2194 / 25 | 599 / 1595 | 361,819.50 | -693,194.00 | 131,582.69 | -462,957.19 | -211.01 | 0.41 | 462,957.19 |
| final | A2 | 2066 / 26 | 548 / 1518 | 292,195.75 | -607,004.25 | 123,010.80 | -437,819.30 | -211.92 | 0.37 | 437,819.30 |
| final | A3 | 1109 / 15 | 305 / 804 | 158,696.00 | -301,203.25 | 66,344.00 | -208,851.25 | -188.32 | 0.40 | 208,851.25 |
| final | A4 | 1600 / 22 | 429 / 1171 | 238,604.50 | -463,510.50 | 95,393.82 | -320,299.82 | -200.19 | 0.40 | 320,299.82 |
| final | A5 | 1312 / 20 | 355 / 957 | 190,751.25 | -361,739.75 | 78,300.92 | -249,289.42 | -190.01 | 0.40 | 249,289.42 |
| final | production_v1 | 1365 / 20 | 356 / 1009 | 194,075.25 | -436,518.75 | 82,077.17 | -324,520.67 | -237.74 | 0.35 | 324,825.67 |
| validation | A0 | 2941 / 13 | 868 / 2073 | 610,811.25 | -1,058,261.25 | 180,444.55 | -627,894.55 | -213.50 | 0.47 | 628,341.08 |
| validation | A1 | 2185 / 9 | 645 / 1540 | 451,315.00 | -773,501.25 | 134,056.17 | -456,242.42 | -208.81 | 0.47 | 456,242.42 |
| validation | A2 | 2026 / 8 | 584 / 1442 | 369,073.75 | -673,316.25 | 123,801.58 | -428,044.08 | -211.28 | 0.43 | 428,044.08 |
| validation | A3 | 1073 / 4 | 311 / 762 | 197,262.50 | -349,452.50 | 65,524.68 | -217,714.68 | -202.90 | 0.45 | 217,714.68 |
| validation | A4 | 1616 / 5 | 476 / 1140 | 313,217.50 | -535,137.50 | 98,737.12 | -320,657.12 | -198.43 | 0.47 | 320,657.12 |
| validation | A5 | 1327 / 4 | 377 / 950 | 238,330.00 | -427,111.25 | 81,026.48 | -269,807.73 | -203.32 | 0.44 | 269,807.73 |
| validation | production_v1 | 1426 / 9 | 431 / 995 | 281,507.50 | -474,187.50 | 87,979.06 | -280,659.06 | -196.82 | 0.47 | 283,755.34 |
| development | A0 | 253 / 8302 | 68 / 185 | 20,668.75 | -37,142.50 | 13,246.23 | -29,719.98 | -117.47 | 0.36 | 30,422.32 |
| development | A1 | 193 / 6220 | 54 / 139 | 14,395.00 | -26,797.50 | 10,103.71 | -22,506.21 | -116.61 | 0.33 | 22,890.01 |
| development | A2 | 179 / 5758 | 49 / 130 | 14,250.00 | -26,887.50 | 9,354.98 | -21,992.48 | -122.86 | 0.34 | 21,992.48 |
| development | A3 | 94 / 3077 | 23 / 71 | 5,878.75 | -14,796.25 | 4,884.30 | -13,801.80 | -146.83 | 0.25 | 13,812.45 |
| development | A4 | 144 / 4560 | 40 / 104 | 10,846.25 | -20,000.00 | 7,531.36 | -16,685.11 | -115.87 | 0.33 | 16,685.11 |
| development | A5 | 120 / 3742 | 30 / 90 | 8,273.75 | -17,130.00 | 6,253.77 | -15,110.02 | -125.92 | 0.30 | 15,110.02 |
| development | production_v1 | 123 / 4037 | 31 / 92 | 7,208.75 | -14,386.25 | 6,434.15 | -13,611.65 | -110.66 | 0.28 | 13,611.65 |

## V1 rejection diagnostics

Each emitted A0 candidate is evaluated against the same-side V2 filters without an artificial V2 cooldown. Its actual V2 emission is shown separately, since alternate entries have different cooldown histories. Outcomes only score the diagnostic afterward; they never decide admission. One candidate can fail multiple filters, so reason counts need not sum to the rejected count.

| Phase | Variant | V1 candidates | Accepted | Rejected correct / incorrect | Accepted precision | Rejected precision | Coverage reduction |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| final | A1 | 3016 | 2155 | 398 / 463 | 48.82% | 46.23% | 28.55% |
| final | A2 | 3016 | 1264 | 828 / 924 | 49.21% | 47.26% | 58.09% |
| final | A3 | 3016 | 1034 | 934 / 1048 | 49.90% | 47.12% | 65.72% |
| final | A4 | 3016 | 994 | 954 / 1068 | 49.90% | 47.18% | 67.04% |
| final | A5 | 3016 | 675 | 1106 / 1235 | 50.96% | 47.24% | 77.62% |
| validation | A1 | 2954 | 2141 | 362 / 451 | 49.42% | 44.53% | 27.52% |
| validation | A2 | 2954 | 1244 | 789 / 921 | 50.72% | 46.14% | 57.89% |
| validation | A3 | 2954 | 986 | 931 / 1037 | 49.59% | 47.31% | 66.62% |
| validation | A4 | 2954 | 1021 | 902 / 1031 | 50.73% | 46.66% | 65.44% |
| validation | A5 | 2954 | 697 | 1066 / 1191 | 50.79% | 47.23% | 76.40% |
| development | A1 | 8555 | 6219 | 1058 / 1278 | 47.24% | 45.29% | 27.31% |
| development | A2 | 8555 | 3789 | 2188 / 2578 | 47.72% | 45.91% | 55.71% |
| development | A3 | 8555 | 2913 | 2594 / 3048 | 48.13% | 45.98% | 65.95% |
| development | A4 | 8555 | 3017 | 2544 / 2994 | 48.13% | 45.94% | 64.73% |
| development | A5 | 8555 | 2083 | 2993 / 3479 | 48.15% | 46.25% | 75.65% |

## Directional confusion matrices

Rows: predicted CALL,PUT; columns: actualUP,DOWN,UNCHANGED. NO TRADE decisions are excluded here and reported in the directional tables.

- final/A0: `[[734, 778, 5], [779, 716, 4]]`.
- final/A1: `[[550, 573, 3], [549, 542, 2]]`.
- final/A2: `[[518, 498, 2], [544, 525, 5]]`.
- final/A3: `[[286, 279, 3], [275, 278, 3]]`.
- final/A4: `[[409, 404, 2], [394, 409, 4]]`.
- final/A5: `[[361, 322, 2], [314, 329, 4]]`.
- final/production_v1: `[[372, 359, 2], [355, 297, 0]]`.
- validation/A0: `[[724, 742, 3], [787, 696, 2]]`.
- validation/A1: `[[563, 536, 3], [580, 512, 0]]`.
- validation/A2: `[[488, 518, 1], [560, 467, 0]]`.
- validation/A3: `[[276, 255, 1], [290, 255, 0]]`.
- validation/A4: `[[402, 400, 1], [452, 366, 0]]`.
- validation/A5: `[[329, 338, 0], [366, 298, 0]]`.
- validation/production_v1: `[[392, 358, 1], [357, 325, 2]]`.
- development/A0: `[[2063, 2354, 12], [2189, 1933, 4]]`.
- development/A1: `[[1596, 1808, 11], [1574, 1420, 4]]`.
- development/A2: `[[1518, 1600, 5], [1431, 1376, 7]]`.
- development/A3: `[[811, 857, 4], [786, 710, 3]]`.
- development/A4: `[[1261, 1323, 5], [1068, 1041, 6]]`.
- development/A5: `[[1038, 1084, 3], [881, 852, 4]]`.
- development/production_v1: `[[1066, 1164, 6], [988, 935, 1]]`.

## Implementation and verification

Backend changes:schemas.py,engine.py,v2.py,holding.py,ablation.py,main.py,migration003,verify_ablation.py,report_ablation.py. Added focused tests:test_v2.py,test_holding.py,test_ablation.py. Optional requirements-dev.txt pins TA-Lib for reference tests.

Frontend changes:types.ts,ConfigurationPanel.tsx,App.tsx,AblationAnalysis.tsx,style.css,configuration/ablation unit tests andv2browser workflow. Existing chart/modal/premium controls remain available.

API:POST /api/backtest/ablation;GET same path forhistory;GET /{id} forstatus/progress;GET /{id}/results;GET /{id}/details with experiment/phase/kind (signals,rejections,options,option_skips);GET /api/ablation/defaults. Existing configuration and playback APIs remain intact.

Independent audit: **passed**, 21 prediction files, 1242 causal prefix rows, 26329 option fill/cost checks. Source/protocol/config-revision snapshots, exact target arithmetic, counts and overlap verified. Prefix replay shares indicator code; option audit does not prove broker fillability.

Exact commands (API directory):

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests -q
.\.venv\Scripts\python.exe -B -u -m app.ablation --start 2023-01-01 --end 2025-12-31
.\.venv\Scripts\python.exe -B -m app.verify_ablation 0c2d35d1-be0c-4691-9658-5c926cc4629b
.\.venv\Scripts\python.exe -B -m app.report_ablation 0c2d35d1-be0c-4691-9658-5c926cc4629b
```

UI commands:`npm.cmd test`, `npm.cmd run build`, `npx.cmd playwright test tests/browser/v2.spec.ts`. Final receipts record actual outcomes; do not infer success from commands merely being listed.

## Decision and limitations

No candidate satisfies predeclared evidence requirements; retain V1. The current active configuration was not changed. A5 is not presumed best.

An80%result on genuinely untouched data is **not demonstrated**. No final period in this database can be newly declared blind after prior inspection. Differences across seven comparisons, correlated sessions, sparse side samples, missing option quotes/cost schedules and execution assumptions limit inference. Confidence intervals are descriptive, not multiple-comparison-adjusted guarantees.

Full per-side option metrics, expiry-category results, monthly option results, daily/month/hour/regime directional results, V1 rejected candidate rows with hypothetical option P&L, all configurations, input hashes and source provenance are in persistent results and local output CSVs. Do not drop unavailable trades or select favorable months when assessing this report.

See V2_RUNNING.md for activation/replay/API instructions. A future recommendation requires frozen prospective data and validation of actual cost/quote coverage. No real-money execution is implemented.

## Answers to the seven research questions

1. **Countertrend entries:** A1 rejected813validation V1 candidates:451incorrect and362correct. Accepted V1 candidates had49.42%precision versus44.53%among rejected candidates. This suggests weak selection information in the HTF filter, but A1 overall validation improvement was not statistically decisive (paired95%includes0).
2. **Late breakouts:** The ATR cap rejects extended candidates, but that does not independently prove lateness caused their losses. No entry-time classifier of future exhaustion was added. The timing alternative was tested directly through A2.
3. **Pullbacks:** A2 validation precision46.95% was below A0?s48.07%. Its later49.86%final result does not make the earlier failed validation disappear. Pullbacks were not a consistently stronger replacement.
4. **ATR filtering:** In validation, the ATR rule rejected1,968V1 candidates:1,037incorrect and931correct. It discarded66.62%of candidates while accepted-candidate precision was49.59%. The improvement is too small/uncertain to justify a robust edge.
5. **Best on unseen data:** No genuinely untouched future period was available. A5 had the highest final historical precision51.80%, but it failed validation at47.11%; choosing it now would select against the final period. Frozen choice remainsA0.
6. **Option profitability:** All variants produced negative net estimates on both validation and final supported trades. Different signal counts make total loss reductions misleading; compare expectancy and unavailable trade counts as well. No variant demonstrated profitable option buying under the declared costs/spread/slippage.
7. **Coverage trade-off:** A5 reduced validation signal frequency20.10to9.05/session while precision fell48.07%to47.11%. A3 reduced it to7.33/session with49.30%precision and uncertainty spanning no improvement. The tested filters do not demonstrate80%accuracy at viable coverage.

## Final option outcomes by direction

| Variant | Side | Evaluated option trades | Wins / losses | Net P&L | Expectancy |
| --- | --- | ---: | ---: | ---: | ---: |
| A0 | PUT | 1481 | 403 / 1078 | -311,041.25 | -210.02 |
| A0 | CALL | 1502 | 396 / 1106 | -344,790.32 | -229.55 |
| A1 | PUT | 1077 | 305 / 772 | -220,743.90 | -204.96 |
| A1 | CALL | 1117 | 294 / 823 | -242,213.29 | -216.84 |
| A2 | PUT | 1058 | 274 / 784 | -218,254.73 | -206.29 |
| A2 | CALL | 1008 | 274 / 734 | -219,564.57 | -217.82 |
| A3 | PUT | 547 | 152 / 395 | -103,665.41 | -189.52 |
| A3 | CALL | 562 | 153 / 409 | -105,185.84 | -187.16 |
| A4 | PUT | 792 | 218 / 574 | -147,969.77 | -186.83 |
| A4 | CALL | 808 | 211 / 597 | -172,330.05 | -213.28 |
| A5 | PUT | 634 | 166 / 468 | -124,257.39 | -195.99 |
| A5 | CALL | 678 | 189 / 489 | -125,032.03 | -184.41 |
| production_v1 | PUT | 642 | 159 / 483 | -160,971.85 | -250.73 |
| production_v1 | CALL | 723 | 197 / 526 | -163,548.82 | -226.21 |

## Final integration receipts and amendments

- Backend:68tests passed, including V1 compatibility, V2 live/history and future-mutation checks, all six variants, fee/lot/fill timing, immutable snapshots, completed-run and worker recovery guards. One upstream Starlette/httpx deprecation warning remains.
- React:10tests passed. TypeScript/Vite production build passed.
- Real Edge browser:V2profile/save/replay/AblationAnalysis/persisted results/mobile passed; original dashboard/config/WebSocket playback workflow passed after fixing a Windows-codepage display conversion. The first V2browser attempt exposed transient chart resize overflow; chart containment and waiting for responsive reflow fixed it.
- Real V2replay independent audit passed:a78b56ff-0098-4ae3-aa91-3b8d74eb5438. Its3,000July1?10,2025decisions, indicators, HTFtimestamps, reasons and outcomes exactly matched the frozenA5study predictions.
- PostgreSQL bulk insert/read parity passed using real stored signal rows inside a rolled-back transaction; no test rows remain. Batch persistence reduces database roundtrips without changing payloads.
- After the saved-study audit, descriptive regime summaries were corrected to exclude off-session source minutes. Original phase files and executing source are preserved; regime_correction.json records old/new summaries. All directional/option metrics, prediction CSVs and the frozen selection were asserted unchanged.
- Post-study code amendments are recorded in post_study_changes.json:only ablation persistence/recovery/re-execution/regime-summary handling and typed API responses changed. engine.py,v2.py,holding.py,schemas.py stayed identical to the audited executing source.
- Original active Default NIFTY revision3 remains active. Experimental V2sample configurations are inactive. Existing completed memory replay sessions were backed up before API restart. API3006/UI3005serve the new source.
- The existing independent verification was not bypassed:verification.json preserves original execution-source hashes and every audited file. Do not rerun against modified current source and overwrite that receipt. Postprocessing has its own documented parity receipt.

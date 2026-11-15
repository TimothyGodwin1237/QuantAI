# Rule-Based Engine — completed historical study

**80% directional precision was not demonstrated. These historical results do not establish live readiness or option profitability.**

Study `study_20261115T085012Z_ab9583`. Strategy `ema-adx-breakout-v1`. Selection frozen `2026-11-15T09:01:01.323015+00:00` before final OHLC access.

## Chronology

| Role | First day | Last day | Observed sessions |
| --- | --- | --- | --- |
| development | 2020-01-01 | 2023-12-06 | 973 |
| validation | 2023-12-07 | 2025-04-03 | 325 |
| historical_final | 2025-04-04 | 2026-07-31 | 325 |

Dates are inclusive, Asia/Kolkata. No random splits. No model is fitted. Eleven fixed rule configurations are evaluated on matched chronological windows; validation is divided into three ordered thirds. Only validation chooses the final configuration. Historical final dates were previously examined in the project, so this is not a genuinely untouched final test. Future observations still need a prospective freeze and evaluation.

## Outcome definition

Signal price is the completed aggregate close; target is the exact underlying1-minute close at decision+horizon. CALL correct when higher; PUT correct when lower; unchanged incorrect. NO TRADE is excluded from precision. Missing target/path is unavailable, not a win/loss. No nearest-price interpolation. All switches/parameters other than the declared timeframe/horizon factor stay at defaults. Overlap disabled. Coverage denominator includes scheduled aggregate decisions, warmup and explicit incomplete markers.

## Every development / validation comparison

| # | Timeframe | Horizon | Dev signals | Dev precision | Validation evaluated | Val CALL / PUT | Val precision | Val coverage | Support |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 5m | 5 | 9298 | 48.65% | 2956 | 1545 / 1411 | 48.75% | 12.13% | True |
| 1 | 1m | 5 | 19608 | 48.18% | 6233 | 3166 / 3067 | 46.74% | 5.11% | True |
| 2 | 3m | 5 | 10845 | 48.58% | 3447 | 1766 / 1681 | 48.94% | 8.48% | True |
| 3 | 10m | 5 | 5230 | 48.06% | 1556 | 837 / 719 | 47.11% | 12.94% | True |
| 4 | 15m | 5 | 3352 | 49.25% | 1009 | 540 / 469 | 50.25% | 12.42% | True |
| 5 | 30m | 5 | 1586 | 47.67% | 489 | 265 / 224 | 49.90% | 12.54% | True |
| 6 | 5m | 1 | 9298 | 51.46% | 2956 | 1545 / 1411 | 49.29% | 12.13% | True |
| 7 | 5m | 3 | 9298 | 48.17% | 2956 | 1545 / 1411 | 46.41% | 12.13% | True |
| 8 | 5m | 10 | 6733 | 48.82% | 2158 | 1144 / 1014 | 47.03% | 8.85% | True |
| 9 | 5m | 15 | 5686 | 49.29% | 1813 | 967 / 846 | 49.92% | 7.44% | True |
| 10 | 5m | 30 | 3805 | 50.89% | 1225 | 652 / 573 | 50.86% | 5.03% | True |

## Chronological validation thirds

| Candidate | Third | Evaluated | Correct | Precision | Coverage |
| --- | --- | --- | --- | --- | --- |
| 0 | 1 | 1076 | 529 | 49.16% | 13.16% |
| 0 | 2 | 842 | 392 | 46.56% | 10.40% |
| 0 | 3 | 1038 | 520 | 50.10% | 12.81% |
| 1 | 1 | 2118 | 979 | 46.22% | 5.18% |
| 1 | 2 | 1948 | 887 | 45.53% | 4.81% |
| 1 | 3 | 2167 | 1047 | 48.32% | 5.35% |
| 2 | 1 | 1213 | 594 | 48.97% | 8.90% |
| 2 | 2 | 1019 | 456 | 44.75% | 7.55% |
| 2 | 3 | 1215 | 637 | 52.43% | 9.00% |
| 3 | 1 | 529 | 237 | 44.80% | 13.12% |
| 3 | 2 | 472 | 226 | 47.88% | 11.81% |
| 3 | 3 | 555 | 270 | 48.65% | 13.89% |
| 4 | 1 | 327 | 147 | 44.95% | 12.00% |
| 4 | 2 | 332 | 176 | 53.01% | 12.30% |
| 4 | 3 | 350 | 184 | 52.57% | 12.96% |
| 5 | 1 | 151 | 68 | 45.03% | 11.54% |
| 5 | 2 | 196 | 110 | 56.12% | 15.12% |
| 5 | 3 | 142 | 66 | 46.48% | 10.96% |
| 6 | 1 | 1076 | 540 | 50.19% | 13.16% |
| 6 | 2 | 842 | 413 | 49.05% | 10.40% |
| 6 | 3 | 1038 | 504 | 48.55% | 12.81% |
| 7 | 1 | 1076 | 509 | 47.30% | 13.16% |
| 7 | 2 | 842 | 391 | 46.44% | 10.40% |
| 7 | 3 | 1038 | 472 | 45.47% | 12.81% |
| 8 | 1 | 786 | 374 | 47.58% | 9.61% |
| 8 | 2 | 617 | 281 | 45.54% | 7.62% |
| 8 | 3 | 755 | 360 | 47.68% | 9.32% |
| 9 | 1 | 649 | 317 | 48.84% | 7.94% |
| 9 | 2 | 527 | 262 | 49.72% | 6.51% |
| 9 | 3 | 637 | 326 | 51.18% | 7.86% |
| 10 | 1 | 448 | 236 | 52.68% | 5.48% |
| 10 | 2 | 367 | 174 | 47.41% | 4.53% |
| 10 | 3 | 410 | 213 | 51.95% | 5.06% |

Chosen candidate **9**: `{'candle_timeframe': '5m', 'prediction_horizon_minutes': 15, 'ema_fast': 9, 'ema_slow': 21, 'adx_period': 14, 'adx_threshold': 25, 'enable_breakout_filter': True, 'enable_adx_filter': True, 'enable_trend_filter': True, 'allow_overlapping_predictions': False}`. Adequate-support check passed: `True`. Support passing is separate from the80%accuracy objective. Ranking/source/protocol/candidate hashes checked against preserved source snapshots.

## Frozen final historical evaluation

| Candidate | CALL | PUT | NO TRADE | Evaluated | Correct | Incorrect | Unavailable | Precision | Coverage | Signals/session |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 0 | 1639 | 1678 | 21058 | 3317 | 1624 | 1693 | 0 | 48.96% | 13.61% | 10.206 |
| 9 | 985 | 1044 | 22346 | 2029 | 1015 | 1014 | 0 | 50.02% | 8.32% | 6.243 |

### Candidate0: `72b49158-b757-44d5-aa13-81bd047af1eb`

| Side | Signals | Evaluated | Correct | Incorrect | Precision |
| --- | --- | --- | --- | --- | --- |
| call | 1639 | 1639 | 836 | 803 | 51.01% |
| put | 1678 | 1678 | 788 | 890 | 46.96% |

Wilson95%: `['47.26%', '50.66%']`. Day-block bootstrap95%: `['47.21%', '50.60%']`. Intervals are descriptive, not corrected for parameter search, drift or inter-day dependence.

Monthly outcomes:

| Month | CALL | PUT | Evaluated | Precision | Coverage |
| --- | --- | --- | --- | --- | --- |
| 2025-04 | 140 | 69 | 209 | 50.24% | 17.42% |
| 2025-05 | 79 | 94 | 173 | 47.98% | 10.98% |
| 2025-06 | 122 | 82 | 204 | 47.55% | 12.95% |
| 2025-07 | 84 | 117 | 201 | 44.28% | 11.65% |
| 2025-08 | 81 | 89 | 170 | 53.53% | 11.93% |
| 2025-09 | 116 | 92 | 208 | 45.67% | 12.61% |
| 2025-10 | 136 | 79 | 215 | 46.98% | 14.33% |
| 2025-11 | 137 | 66 | 203 | 51.23% | 14.25% |
| 2025-12 | 56 | 127 | 183 | 50.27% | 11.09% |
| 2026-01 | 76 | 126 | 202 | 47.03% | 13.47% |
| 2026-02 | 70 | 127 | 197 | 47.72% | 13.13% |
| 2026-03 | 103 | 171 | 274 | 51.46% | 19.23% |
| 2026-04 | 133 | 104 | 237 | 53.16% | 15.80% |
| 2026-05 | 93 | 122 | 215 | 48.37% | 15.09% |
| 2026-06 | 104 | 103 | 207 | 48.31% | 13.14% |
| 2026-07 | 109 | 110 | 219 | 48.86% | 12.70% |

### Candidate9: `9fd96de1-1540-49c8-8fd2-1ee3dfbc8346`

| Side | Signals | Evaluated | Correct | Incorrect | Precision |
| --- | --- | --- | --- | --- | --- |
| call | 985 | 985 | 532 | 453 | 54.01% |
| put | 1044 | 1044 | 483 | 561 | 46.26% |

Wilson95%: `['47.85%', '52.20%']`. Day-block bootstrap95%: `['47.64%', '52.28%']`. Intervals are descriptive, not corrected for parameter search, drift or inter-day dependence.

Monthly outcomes:

| Month | CALL | PUT | Evaluated | Precision | Coverage |
| --- | --- | --- | --- | --- | --- |
| 2025-04 | 77 | 45 | 122 | 58.20% | 10.17% |
| 2025-05 | 46 | 61 | 107 | 48.60% | 6.79% |
| 2025-06 | 77 | 49 | 126 | 43.65% | 8.00% |
| 2025-07 | 55 | 77 | 132 | 41.67% | 7.65% |
| 2025-08 | 46 | 56 | 102 | 43.14% | 7.16% |
| 2025-09 | 73 | 64 | 137 | 49.64% | 8.30% |
| 2025-10 | 85 | 49 | 134 | 52.99% | 8.93% |
| 2025-11 | 76 | 39 | 115 | 62.61% | 8.07% |
| 2025-12 | 33 | 79 | 112 | 52.68% | 6.79% |
| 2026-01 | 46 | 80 | 126 | 46.83% | 8.40% |
| 2026-02 | 48 | 78 | 126 | 43.65% | 8.40% |
| 2026-03 | 61 | 98 | 159 | 52.20% | 11.16% |
| 2026-04 | 71 | 61 | 132 | 57.58% | 8.80% |
| 2026-05 | 57 | 76 | 133 | 48.12% | 9.33% |
| 2026-06 | 62 | 68 | 130 | 47.69% | 8.25% |
| 2026-07 | 72 | 64 | 136 | 50.74% | 7.88% |

## Integrity and limitations

All11 candidates and the original source/config/data/version hashes are preserved. Two earlier incomplete pre-selection attempts remain with explicit interrupted receipts: one corrected fully missing bucket accounting; one corrected bounded-live versus long-history indicator seeding. They are not completed studies and were not used for choosing an outcome. Current production includes configuration activation/version and replay-delivery corrections that do not change historical indicators/rules/outcome logic; the study source is separately archived.

The independent audit recomputes exact targets, outcomes, denominators, overlap and prefix decisions for saved final runs. Refer to runtime/audits and PROGRESS.md for actual outcomes. Source data quality and observed-session completeness need further vendor/exchange review. Ordinary Mon-Fri sessions only; special/weekend sessions excluded. Index volume not a rule input. There is no broker execution or profitability model.

No rule configuration is promoted as an80%solution. The default remains active; research configurations are inactive and their results are visible in Backtest History. Do not tune the already scored final period. Any next comparison needs a predeclared pre-final development protocol and a future untouched evaluation.

Use RUNNING.md for API/UI/test commands. Backend port3003, UI5174. All decision/metric/config storage is confined to new rule_based_engine_* tables; source candles were not modified.

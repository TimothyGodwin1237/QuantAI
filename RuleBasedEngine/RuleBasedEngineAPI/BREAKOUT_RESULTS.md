# Breakout confirmation study ? verified historical findings

**No tested change established a reliable improvement or achieved 80% directional precision. The original active rule revision remains unchanged.**

Study: `breakouts_20261115T105759Z_d3e823`. Eight predeclared rule configurations; no 2026 candles were loaded. All results are retrospective, including 2025; a genuinely untouched future period is still required. No option-profit or fee optimization was performed.

## Implemented behavior

- Original previous-candle breakout remains the default, with exact archived parity checked on 525 decisions / 100 signals from January 2?10, 2024.
- Optional same-session range breakout uses six prior completed candles, excluding the current bar. The buffer is a fraction of their average high?low range; no new indicator was introduced.
- Hold/retest modes freeze the original level and scale. Entry is on a subsequent completed candle, never backdated to the breakout. Confirmation expires after three bars; gaps/session changes cancel pending setups.
- Optional return-to-fast-EMA reset limits repeated directional entries. Optional EMA-distance and rejection-wick caps are independently configurable.
- Live and historical processing share the same decision pass. Pending setup state is retained between live polls and reset when configuration changes.
- New controls are available under **Configuration ? Breakout confirmation and entry quality**. They are experimental controls, not a recommendation to activate them. Save, Activate, and Fetch remain separate.
- Fixed a configuration UI bug where a background refresh could replace a new unsaved profile with the existing profile. Regression and browser checks cover it. During the failed test a saved revision was created, then restored through a new revision; the active default remained version 3 throughout.

## Chronology and definitions

- Development: four half-year windows spanning 2023?2024, 490 observed regular sessions. Historical warmup precedes the first period; no target crosses a session boundary.
- Comparison choice was frozen before loading 2025 candles. Confirmation: two half-years in 2025, 247 observed sessions.
- Identical 5-minute candles / 5-minute future exact-close target / EMA9 and EMA21 / WilderADX14 >25 across every candidate.
- CALL is correct only if the future close is higher; PUT only if lower. Unchanged is incorrect; missing targets unavailable; NO TRADE excluded from directional precision. These are not TP/SL outcomes.
- Each emitted prediction is non-overlapping. A new signal may still represent continuation of the same market move; the setup-reset candidate explicitly tests a stricter re-entry rule.
- No 2026 tuning, evaluation, or outcome data was used in this study. Known historical periods cannot be presented as blind future tests.

## Aggregate development results

| Rule | CALL / PUT | Evaluated | Precision | Coverage | Signals/session | Day-bootstrap 95% | Supported |
| --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| original | 2448 / 2183 | 4631 | 48.41% | 12.60% | 9.45 | 47.03% to 49.81% | baseline |
| range_close | 1344 / 1202 | 2546 | 47.84% | 6.93% | 5.20 | 45.94% to 49.77% | False |
| range_buffer | 1123 / 1033 | 2156 | 48.14% | 5.87% | 4.40 | 45.96% to 50.36% | False |
| range_hold | 517 / 442 | 959 | 50.05% | 2.61% | 1.96 | 47.02% to 52.85% | False |
| range_retest | 174 / 146 | 320 | 49.38% | 0.87% | 0.65 | 43.62% to 54.64% | False |
| setup_reset | 821 / 765 | 1586 | 48.61% | 4.32% | 3.24 | 46.08% to 51.18% | False |
| extension_cap | 1560 / 1398 | 2958 | 48.28% | 8.05% | 6.04 | 46.63% to 50.10% | False |
| wick_cap | 2017 / 1778 | 3795 | 47.83% | 10.33% | 7.74 | 46.32% to 49.29% | False |

## Every chronological window

| Rule / phase | Period | CALL / PUT | Correct / incorrect | Precision | Coverage | Signals/session |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| original / development | 2023-01-01 to 2023-06-30 | 607 / 544 | 550 / 601 | 47.78% | 12.58% | 9.43 |
| original / development | 2023-07-01 to 2023-12-31 | 735 / 554 | 624 / 665 | 48.41% | 13.97% | 10.48 |
| original / development | 2024-01-01 to 2024-06-30 | 594 / 513 | 549 / 558 | 49.59% | 12.30% | 9.22 |
| original / development | 2024-07-01 to 2024-12-31 | 512 / 572 | 519 / 565 | 47.88% | 11.56% | 8.67 |
| range_close / development | 2023-01-01 to 2023-06-30 | 342 / 320 | 321 / 341 | 48.49% | 7.23% | 5.43 |
| range_close / development | 2023-07-01 to 2023-12-31 | 405 / 318 | 350 / 373 | 48.41% | 7.84% | 5.88 |
| range_close / development | 2024-01-01 to 2024-06-30 | 322 / 285 | 302 / 305 | 49.75% | 6.74% | 5.06 |
| range_close / development | 2024-07-01 to 2024-12-31 | 275 / 279 | 245 / 309 | 44.22% | 5.91% | 4.43 |
| range_buffer / development | 2023-01-01 to 2023-06-30 | 280 / 274 | 273 / 281 | 49.28% | 6.05% | 4.54 |
| range_buffer / development | 2023-07-01 to 2023-12-31 | 351 / 270 | 304 / 317 | 48.95% | 6.73% | 5.05 |
| range_buffer / development | 2024-01-01 to 2024-06-30 | 263 / 237 | 252 / 248 | 50.40% | 5.56% | 4.17 |
| range_buffer / development | 2024-07-01 to 2024-12-31 | 229 / 252 | 209 / 272 | 43.45% | 5.13% | 3.85 |
| range_hold / development | 2023-01-01 to 2023-06-30 | 130 / 120 | 130 / 120 | 52.00% | 2.73% | 2.05 |
| range_hold / development | 2023-07-01 to 2023-12-31 | 160 / 117 | 140 / 137 | 50.54% | 3.00% | 2.25 |
| range_hold / development | 2024-01-01 to 2024-06-30 | 118 / 96 | 111 / 103 | 51.87% | 2.38% | 1.78 |
| range_hold / development | 2024-07-01 to 2024-12-31 | 109 / 109 | 99 / 119 | 45.41% | 2.33% | 1.74 |
| range_retest / development | 2023-01-01 to 2023-06-30 | 47 / 42 | 44 / 45 | 49.44% | 0.97% | 0.73 |
| range_retest / development | 2023-07-01 to 2023-12-31 | 53 / 37 | 48 / 42 | 53.33% | 0.98% | 0.73 |
| range_retest / development | 2024-01-01 to 2024-06-30 | 39 / 34 | 32 / 41 | 43.84% | 0.81% | 0.61 |
| range_retest / development | 2024-07-01 to 2024-12-31 | 35 / 33 | 34 / 34 | 50.00% | 0.73% | 0.54 |
| setup_reset / development | 2023-01-01 to 2023-06-30 | 198 / 187 | 189 / 196 | 49.09% | 4.21% | 3.16 |
| setup_reset / development | 2023-07-01 to 2023-12-31 | 238 / 195 | 204 / 229 | 47.11% | 4.69% | 3.52 |
| setup_reset / development | 2024-01-01 to 2024-06-30 | 201 / 175 | 185 / 191 | 49.20% | 4.18% | 3.13 |
| setup_reset / development | 2024-07-01 to 2024-12-31 | 184 / 208 | 193 / 199 | 49.23% | 4.18% | 3.14 |
| extension_cap / development | 2023-01-01 to 2023-06-30 | 391 / 335 | 347 / 379 | 47.80% | 7.93% | 5.95 |
| extension_cap / development | 2023-07-01 to 2023-12-31 | 460 / 341 | 387 / 414 | 48.31% | 8.68% | 6.51 |
| extension_cap / development | 2024-01-01 to 2024-06-30 | 393 / 340 | 364 / 369 | 49.66% | 8.14% | 6.11 |
| extension_cap / development | 2024-07-01 to 2024-12-31 | 316 / 382 | 330 / 368 | 47.28% | 7.45% | 5.58 |
| wick_cap / development | 2023-01-01 to 2023-06-30 | 496 / 443 | 446 / 493 | 47.50% | 10.26% | 7.70 |
| wick_cap / development | 2023-07-01 to 2023-12-31 | 621 / 458 | 514 / 565 | 47.64% | 11.70% | 8.77 |
| wick_cap / development | 2024-01-01 to 2024-06-30 | 488 / 407 | 434 / 461 | 48.49% | 9.94% | 7.46 |
| wick_cap / development | 2024-07-01 to 2024-12-31 | 412 / 470 | 421 / 461 | 47.73% | 9.41% | 7.06 |
| original / confirmation | 2025-01-01 to 2025-06-30 | 662 / 507 | 573 / 596 | 49.02% | 12.78% | 9.58 |
| original / confirmation | 2025-07-01 to 2025-12-31 | 610 / 570 | 572 / 608 | 48.47% | 12.59% | 9.44 |
| wick_cap / confirmation | 2025-01-01 to 2025-06-30 | 552 / 416 | 478 / 490 | 49.38% | 10.58% | 7.93 |
| wick_cap / confirmation | 2025-07-01 to 2025-12-31 | 505 / 459 | 467 / 497 | 48.44% | 10.28% | 7.71 |

## Frozen 2025 confirmation

No candidate passed the predeclared development-support criteria. The wick cap had the highest worst-half precision, so it was frozen strictly as a diagnostic comparator, not promoted. Its aggregate development precision was actually worse than the original.

| Rule | CALL / PUT | Correct / incorrect | Precision | Coverage | Signals/session | Wilson 95% |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| original | 1272 / 1077 | 1145 / 1204 | 48.74% | 12.68% | 9.51 | 46.73% to 50.77% |
| wick_cap | 1057 / 875 | 945 / 987 | 48.91% | 10.43% | 7.82 | 46.69% to 51.14% |

Paired-day bootstrap 95% interval for the 2025 precision difference: **-0.86 to +1.20 percentage points** (zero is inside). No statistically convincing increase.

### Directional confusion matrices

Rows = emitted CALL, PUT; columns = actual UP, DOWN, UNCHANGED. Missing outcomes excluded. NO TRADE counts are shown separately in the full metrics.

- development / original: `[[1165, 1277, 6], [1104, 1077, 2]]`; CALL precision 47.59%, PUT precision 49.34%; NO TRADE 32119.
- development / range_close: `[[642, 698, 4], [626, 576, 0]]`; CALL precision 47.77%, PUT precision 47.92%; NO TRADE 34204.
- development / range_buffer: `[[545, 575, 3], [540, 493, 0]]`; CALL precision 48.53%, PUT precision 47.73%; NO TRADE 34594.
- development / range_hold: `[[267, 249, 1], [229, 213, 0]]`; CALL precision 51.64%, PUT precision 48.19%; NO TRADE 35791.
- development / range_retest: `[[81, 93, 0], [69, 77, 0]]`; CALL precision 46.55%, PUT precision 52.74%; NO TRADE 36430.
- development / setup_reset: `[[386, 434, 1], [379, 385, 1]]`; CALL precision 47.02%, PUT precision 50.33%; NO TRADE 35164.
- development / extension_cap: `[[737, 819, 4], [706, 691, 1]]`; CALL precision 47.24%, PUT precision 49.43%; NO TRADE 33792.
- development / wick_cap: `[[940, 1073, 4], [901, 875, 2]]`; CALL precision 46.60%, PUT precision 49.21%; NO TRADE 32955.
- confirmation / original: `[[665, 604, 3], [596, 480, 1]]`; CALL precision 52.28%, PUT precision 44.57%; NO TRADE 16176.
- confirmation / wick_cap: `[[548, 507, 2], [477, 397, 1]]`; CALL precision 51.84%, PUT precision 45.37%; NO TRADE 16593.

## Why the proposed changes were not promoted

- Returning inside the original prior-candle level happened after 1,799 of 4,631 baseline signals. Of 2,389 incorrect predictions, 1,482 returned inside that level. But 317 correct predictions also did so. This is a retrospective path diagnosis, not a causal filter that can be applied at entry.
- Hold confirmation reduced signals from 9.45 to 1.96/session, but precision was only 50.05%. Its second half of 2024 fell to 45.41%. Lower signal count alone did not establish edge.
- Retest confirmation produced only 320 total development signals, failed the minimum 100 evaluated per half-year requirement, and had 49.38% precision. It misses many moves without demonstrating more reliable direction.
- Setup reset reduced repeated entries but yielded 48.61% precision. Extension and wick caps did not consistently improve the original rules.
- A stronger breakout definition is implementable, but these particular definitions do not demonstrate predictive follow-through over this unchanged 5-minute target. Do not combine unsupported filters hoping to manufacture 80%.

## Reproducibility and validation

From `RuleBasedEngine/RuleBasedEngineAPI`:

```powershell
.\.venv\Scripts\python.exe -B -m pytest tests -q
.\.venv\Scripts\python.exe -B -u -m app.breakout_study
.\.venv\Scripts\python.exe -B -m app.verify_breakout_study runtime/studies/breakouts_20261115T105759Z_d3e823
.\.venv\Scripts\python.exe -B -m app.audit ba9a5eb0-f9ed-437b-9cc2-20c17c20fca6
```

Do not rerun the completed study unnecessarily. It has archived source hashes, dependency versions, protocol/configuration hashes, bounded input hashes, per-candidate compressed predictions, metrics, `experiments.csv`, and frozen selection. Study outputs are local files; backtest results are not written to the database.

From `RuleBasedEngine/RuleBasedEngineUI`:

```powershell
npm.cmd test
npm.cmd run build
npx.cmd playwright test tests/browser/breakout.spec.ts tests/browser/workflow.spec.ts
```

Backend:49 passed with one upstream Starlette/httpx deprecation warning. UI:8 passed. TypeScript/Vite build passed. Browser: original workflow passed; new mode initially exposed the draft-refresh bug, then passed after the fix. Real pre-2026 replay audit passed (receipt under runtime/audits). Full saved-study verification passed: all10prediction CSVs, archived source/protocol hashes, independent outcomes/counts/overlap, and228future-free prefix decisions; receipt in verification.json. The verifier emitted a pandas float_precision deprecation warning without failing.

## Limitations and next step

80% has not been achieved. No change was automatically activated, and no live-readiness or profitability claim is justified. Intervals are descriptive, unadjusted for multiple comparisons and longer-range regime dependence. Source timestamps and data provenance remain dependent on the existing database.

Stop this parameter family here. A separate next study could test a predeclared opening-range/key-level setup on development data, with a minimum movement size justified in advance and the original target retained for comparison. That would be new research, not evidence that these implemented controls already solve the problem. Any candidate needs frozen prospective evaluation on genuinely unseen data.

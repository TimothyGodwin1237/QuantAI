# Entry AI continuation: evidence and production corrections

The 2-3 distinct signals/session and high directional-precision objectives are **not achieved**. Neither the additional option-IV information nor corrected source data demonstrated a repeatable directional advantage. No research architecture, feature set, threshold or quality gate was promoted or relaxed. Confirmed input-cleaning defects were fixed for correctness, independently of this negative performance finding.

## Preserved baseline and chronology

Original run: `artifacts/entry_ai/model_2026-10-29_(14.04.34)`. Its artifacts remain unchanged. Nominal fitting is 2020-2024, with the first eligible fitted examples in August 2020 because of option-context availability. Q1 2025 fits calibration, Q2 audits it without refitting, and H2 2025 selects the policy. No saved 2026 evaluation exists for this exact baseline.

Verified H2 2025 baseline: 165 events across 125 sessions (1.32/session), 64 CALL and 101 PUT. Correct/opposite/NO_TRADE outcomes: 71/91/3. Strict precision 43.03%, resolved 43.83%, Stage2 AUC 0.51364 and accuracy 51.69%. CALL outcomes are 29/33/2; PUT outcomes 42/58/1. Integrity verification passed, deployment eligibility remained false, status rejected_validation. These H2 policy-selection results are retrospective, not an independent future test.

All new research uses pre-2026 rolling chronological comparisons. For evaluation year Y (2023, 2024, 2025), fit through Y-2, calibrate on Q1 of Y-1, audit calibration on Q2, select policy on H2, then freeze before Y. Fitting and calibration purge 30 minutes at boundaries. Primary supervision remains the existing 24-minute first-close-passage target. The corrected-input comparisons assert identical evaluation timestamps and labels against baseline in each year; some historical training labels change because malformed sources previously contaminated ATR, which is explicitly recorded in corrected.json.

2026 was not loaded, scored, used for selection or tuned during this work. It was inspected in older work and cannot be called a blind holdout. A genuinely new chronological period is still required for independent confirmation.

## Findings supported by evidence

1. Directional discrimination remains weak. Pooled original walk-forward Stage2 AUC is 0.52344; corrected-input AUC is 0.52259. Adding the two lagged IV coordinates worsened Stage2 AUC in every comparison year. More extreme confidence thresholds cannot create missing ranking information.
2. Source eligibility was applied too late. 833 off-minute candles survived the original cleaning and influenced indicators before post-feature removal. Across 28 affected 2021 dates, clean finite-feature rows rise from 420 to 9,739 and native event candidates from 29 to 666 when invalid sources are removed first. This is a data-correctness finding, not evidence of predictive improvement.
3. A confirmed exchange mock session, 2022-04-09, supplied 235 source candles and contaminated 369 next-session previous-day anchors. It is now excluded before features for new runs. Other Saturdays remain eligible; they are not assumed to be mock sessions. Official source: https://nsearchives.nseindia.com/content/circulars/CMTR51892.pdf
4. The dominant missed-opportunity reasons are the causal event trigger, wrong causal side, Stage1 score and direction margin; cooldown explains few misses. Under the fixed opportunity definition, baseline counts among 5,204 missed opportunities include 1,371 event-trigger failures, 998 direction failures, 1,057 Stage1 failures, 1,263 margin failures and only 20 cooldown failures. These are ordered first-failure attributions, not causal estimates of what relaxing each filter would improve.
5. The index-volume series changes from zero to positive on 2025-11-03. Original provider-response lineage is unavailable. Values were preserved; no claim that they are fabricated or should be discarded is justified. Historical option delivery latency is also unavailable, so the tested completed-bar lag is an explicit assumption.

## Completed comparisons and coverage

The earlier 15 completed probability/weighting experiments were reused, not refit. The new studies add nine matched-population IV comparisons (core, 1-minute lag, 3-minute sensitivity across three years) and three corrected-input comparisons. The IV five-minute-change feature was excluded before fitting for insufficient matched retention; only the two well-covered level features were tested. No post-hoc winner was selected from the lag sensitivities.

| Year | Baseline events/session | Corrected events/session | Baseline strict | Corrected strict | Baseline resolved | Corrected resolved |
|---|---:|---:|---:|---:|---:|---:|
| 2023 | 313 / 245 = 1.278 | 405 / 245 = 1.653 | 53.67% | 52.59% | 54.19% | 53.79% |
| 2024 | 424 / 248 = 1.710 | 427 / 248 = 1.722 | 51.89% | 51.52% | 52.01% | 51.64% |
| 2025 | 442 / 248 = 1.782 | 432 / 248 = 1.742 | 50.00% | 45.83% | 50.34% | 46.26% |

Across 741 sessions, baseline has 1,384 qualified prediction bars and 1,179 distinct events; corrected input has 1,483 qualified bars and 1,264 distinct events. Pooled strict precision is 51.65% versus 49.92%. The 3,000 paired calendar-week bootstrap interval for the corrected-minus-baseline difference is [-3.82,+0.50] percentage points. This does not establish improvement and is not adjusted for all prior research comparisons.

Session frequencies (baseline -> corrected): zero events 28.34% -> 22.00%; one 26.18% -> 27.67%; 2-3 events 34.14% -> 39.27%; more than three 11.34% -> 11.07%. Means are 1.591 -> 1.706, below the 2-3 average objective. No per-day quota is imposed.

Large opportunities use the fixed existing retrospective definition: 30-minute expansion of max(0.15%, 3 ATR), one-to-one matching, a signal before the target hit with at least 50% of the target remaining. This is separate from the primary classification target. Capture is 171/5,375 (3.18%) baseline and 181/5,375 (3.37%) corrected. Misses are 5,204 and 5,194. It does not represent every visually appealing chart swing.

The matched IV baseline has 1,162 events, 1.568/session and 51.81% strict precision. The 1-minute IV variant has 1,281 events, 1.729/session and 52.15% strict precision; the strict difference interval is [-1.76,+2.50]pp and its AUC deteriorates in all three years. The 3-minute sensitivity has 1,352 events, 1.825/session and 51.55% strict precision. Both are rejected as production improvements.

Detailed per-window and pooled precision/recall, calibration, class supports, label distributions, confusion matrices, daily distributions, emission/abstention, opportunity failures and uncertainty are retained in:

- `candle_quality_20261104/comparison/comparison.json` and `comparison_report.md`.
- `option_surface_20261104/comparison.json` and `comparison_report.md`.
- Each fold's `results.json`, `predictions.csv`, frozen policy, fit metadata, memberships and completion hashes.

Pooled signal confusion matrices, rows actual and columns predicted in CALL, PUT, NO_TRADE order:

```
Baseline                      Corrected inputs
[[291,283,123042],             [[297,306,123013],
 [280,318,120560],              [313,334,120511],
 [  4,  3, 11728]]              [  8,  6, 11721]]
```

CALL signal precision: 50.61% (291/575) -> 48.06% (297/618). PUT: 52.65% (318/604) -> 51.70% (334/646). All-candle CALL recall: 291/123,616 -> 297/123,616; PUT recall: 318/121,158 -> 334/121,158. Large abstention is not directional success.

Pooled Stage2 confusion matrices, rows actual and columns predicted in PUT, CALL order:

```
Baseline                  Corrected inputs
[[4872,5004],             [[4895,4981],
 [4577,5275]]              [4583,5269]]
```

The underlying Stage2 population contains 9,876 PUT and 9,852 CALL move rows. Accuracy is 51.43% -> 51.52%, compared with a 50.06% majority baseline; balanced accuracy 51.44% -> 51.52%. These tiny changes do not justify a stronger-direction claim.

## Production changes and compatibility

- `entry_ai/raw_events/preprocessing.py`: explicit legacy and corrected versions; exact minute-grid and confirmed-mock rejection with row-level reasons.
- `workflow_data.py`: filtering before causal features for fresh runs, compact snapshots and fingerprints retained, legacy default for existing callers, inherited replay preprocessing, fail-closed unknown/mismatched versions.
- `runtime.py`: the same versioned source/feature path as training, excluded-source abstention and trace, empty-history handling.
- `preprocessing_audit.py` / `workflow_verify.py`: independent exclusion reconstruction and accounting; original gates and checks retained, one additional integrity check.
- `workflow.py`: saved preprocessing metadata; no learner, target, policy or threshold changes.
- `compatibility.py`: byte-identical legacy transfer with archived-source validation and mandatory fresh full verification, never an overwritten original or a bypass of source hashes.
- `strategyMonitorAPI/src/services/signals.service.js`: discovery rejects source-incompatible models before replay; lexical and symlink containment plus pinned source hashes. Offline restrictions remain unchanged.
- Focused regression tests cover source causality, mock exclusion, valid Saturday retention, legacy fingerprints, version inheritance, runtime parity, archive identity, source tampering and discovery. The database/WebSocket integration test stores its receipt outside an incorrectly hardcoded evaluation_2026 directory.

Original model is preserved. Compatibility run `artifacts/entry_ai/legacy_compat_2026-11-05_(17.33.55)` has the original learned models, policy, inputs and predictions byte-for-byte, with a new independent verification against current production sources. It remains rejected_validation and offline-only. This is compatibility preservation, not model promotion.

## Validation commands and results

From `D:\QuantAI\quantEngine` unless specified:

```
.\.venv\Scripts\python.exe -B -u -m research.option_surface_20261104.verify
.\.venv\Scripts\python.exe -B -u -m research.candle_quality_20261104.verify_correction
.\.venv\Scripts\python.exe -B -u -m research.november_results
.\.venv\Scripts\python.exe -B -u -m research.verify_archived_november_evidence
.\.venv\Scripts\python.exe -B -m pytest -q
.\.venv\Scripts\python.exe -B -m entry_ai.verify_classification_run 'artifacts/entry_ai/legacy_compat_2026-11-05_(17.33.55)'
```

All exited 0. Research audits: 16/16 IV integrity checks and 10/10 corrected-input checks. The archive check confirms all completed original evidence remains unchanged under the preserved original source environment. Full pytest: 263 passed, 57 joblib/NumPy deprecation warnings. Initial unapplied patch tests failed on missing new interfaces due to CRLF patch context; after applying the patch correctly, all focused and full tests passed.

From `D:\QuantAI\strategyMonitorAPI`:

```
npm test
$env:DEVELOPMENT_RUN_ID='legacy_compat_2026-11-05_(17.33.55)'
$env:DEVELOPMENT_REPLAY_DAY='2025-07-02'
npm run test:raw-event
```

18 unit tests passed. The real database/Python/WebSocket integration passed: 375 candles, 30 native candidates, one signal, zero score difference, exact batch/prefix/single-candle parity. This is transport/runtime parity, not another precision experiment.

Fresh corrected-input production run `model_2026-11-05_(17.36.43)` completed end-to-end using the unchanged standard command `.\.venv\Scripts\python.exe -B -u -m entry_ai.train`. All 17 independent integrity checks passed. The explicit saved-model verifier also exited 0. Database input fingerprints exactly match the original snapshot; rows fall from 558,381 to 558,146 because the original pipeline had already dropped the 833 off-minute rows after features, while the corrected pipeline additionally excludes 235 mock-session rows before features. Current production source is archived in `production_20261105.zip`, with hashes in `production_20261105_source.json`.

| H2 2025 policy-selection metric | Preserved original | Fresh corrected-input run |
|---|---:|---:|
| Distinct events | 165 | 151 |
| Mean events/session (125 sessions) | 1.320 | 1.208 |
| CALL / PUT | 64 / 101 | 53 / 98 |
| Correct / opposite / NO_TRADE outcomes | 71 / 91 / 3 | 66 / 83 / 2 |
| Strict precision | 43.03% | 43.71% |
| Resolved precision | 43.83% | 44.30% |
| Stage2 ROC AUC | 0.51364 | 0.51390 |
| Fixed large-opportunity capture | 9 / 794 | 11 / 794 |
| Integrity verification | passed | passed |
| Deployment eligible | false | false |

The fresh run has 177 qualified prediction bars and 151 events. Median frequency is one; zero/one/2-3/>3-event sessions are 31.2%/37.6%/26.4%/4.8%. CALL strict precision is 24/53=45.28%, PUT 42/98=42.86%; resolved values are 24/52=46.15% and 42/97=43.30%. Combined strict Wilson interval is [36.05%,51.68%], resolved [36.56%,52.32%]; dependence and repeated selection make these descriptive, not future guarantees.

Fresh all-candle confusion matrix (actual rows, predicted columns CALL/PUT/NO_TRADE):

```
[[24,55,20423],
 [28,42,20367],
 [ 1, 1, 2434]]
```

Its label mix is 47.27% CALL, 47.12% PUT, 5.62% NO_TRADE. Signal emission on known-label candles is 0.348%, abstention 99.652%, and all-candle accuracy is only 5.764%. This exposes the mismatch between frequent small first-passage move labels and rare selected signals; it is not hidden behind a favorable overall-accuracy claim. Labels were not redefined to inflate any metric. Eleven eligible large moves were captured and 783 missed; detailed gate attribution is in the saved results.

The fresh run remains `status: rejected_validation`, `deployment_eligible: false`, `test_evaluated: false`. Its Stage1, sample-count and side-participation checks pass; strict precision, resolved precision and 2-3/session checks fail. It is a diagnostic run using corrected inputs, not a validated replacement.

Fresh-run final commands also exited 0:

```
# quantEngine
.\.venv\Scripts\python.exe -B -m entry_ai.verify_classification_run 'artifacts/entry_ai/model_2026-11-05_(17.36.43)'
# strategyMonitorAPI
$env:DEVELOPMENT_RUN_ID='model_2026-11-05_(17.36.43)'
$env:DEVELOPMENT_REPLAY_DAY='2025-07-02'
npm run test:raw-event
```

Fresh runtime parity also passed: 375 candles, 30 candidates, one signal, zero score difference, exact prefix/single-candle/batch/WebSocket equality. Discovery lists both verified runs as offline-only and omits the source-incompatible original directory; the original artifacts themselves remain preserved. Node syntax checks and scoped `git diff --check` passed. No UI files or README were modified by this task; unrelated pre-existing UI/options work was retained.

## Decision and remaining work

No predictive candidate is promoted. Data-correctness fixes belong in production, but they do not solve the weak continuation-versus-reversal signal. The next justified research step is to establish provider timestamp/volume lineage and collect a prospectively recorded, untouched chronological evaluation period before testing a genuinely new information source. Repeating threshold or lag searches on the same inspected years is not justified by these results. Directional correctness does not establish trading profitability, and none of these runs is approved for live trading.

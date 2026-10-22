# Active movement model evaluation

Status: **rejected_validation; diagnostic replay only**. The requested combination of 2–3 signals per trading day and at least 80% resolved directional precision has not been achieved. This run must not be described as an improved profitable trading model.

## What changed

- Training and inference share observed-session calendar alignment and causal features. Closures do not insert artificial zero-return candles; prior-day levels use the actual preceding traded session.
- Candidate entries use confirmed closed-candle breakouts and reversals. The classifiers are trained on those candidate setups from January 2023 onward.
- The policy targets 2–3 signals per observed session on average, considers both directions, and uses a 12-bar same-direction cooldown and a separate 2-bar reversal cooldown. It does not force a daily quota.
- Policy selection and evaluation process every finite-input candle before excluding rows without complete future outcomes from metrics. Future label availability cannot change cooldown state.
- Model and thresholds were frozen from training/validation before this run's test evaluation. Earlier experiments already inspected the historical test period; fresh prospective data is still needed for an unbiased assessment.

## Results

| Period | Sessions | CALL | PUT | Signals/session | Correct / all signals | Correct / resolved signals |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Validation, January–April 2026 | 78 | 116 | 110 | 2.90 | 101/226 (44.7%) | 101/176 (57.4%) |
| Test, May–July 2026 | 63 | 73 | 71 | 2.29 | 54/144 (37.5%) | 54/108 (50.0%) |
| July 2026 replay | 23 | 16 | 11 | 1.17 | 12/27 (44.4%) | 12/20 (60.0%) |

July increased from one signal in the earlier sparse model to 27, but it still misses the requested daily average. More alerts alone are not evidence of better predictions.

The Stage 2 direction classifier has 52.3% balanced accuracy and 0.533 ROC AUC on 5,029 test setup rows with directional outcomes. The main remaining limitation is weak direction prediction, rather than a replay date-alignment or cooldown failure.

An outcome is the first future **close**, within 12 minutes, to reach either symmetric barrier of `max(0.06%, 1.5 × ATR/close)` from the signal candle's close. Neither barrier reached is unresolved (`NO_TRADE`). Resolved precision excludes these timeouts; strict precision includes them. These are market-direction classification results, not executed option-trade win rates or P&L, and they exclude costs and slippage.

## July 9 screenshot investigation

Times below are candle timestamps in Asia/Kolkata. A closed-candle signal is available one minute later; signals are never backdated to the beginning of a move.

- At 10:41 the new model emits CALL at a close of 24,104.25. The following 10:42 close is 24,112.05, then prices reverse. This is a failed CALL under the stated barrier outcome: detecting the large candle after it closes is too late to capture most of that rise.
- At 10:46 it emits a PUT at 24,040.65, which resolves correctly under the stated outcome.
- The 11:29 PUT remains missed. There is no confirmed reversal setup yet at that candle. Subsequent candles do not pass both movement-strength and learned-direction filters. The old global cooldown is no longer the cause.
- The earlier model's 11:26 CALL is not retained by this policy. The latest direction score is below the required margin. This model therefore does **not** satisfy the request to capture both illustrated moves reliably.

See `manifest.json` for frozen settings, classifier metrics and acceptance failures; `verification.json` for independent reproduction; and `test_replay_predictions.csv` / `replay_metrics.json` for every emitted decision and daily/monthly counts.

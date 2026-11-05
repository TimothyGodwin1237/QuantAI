# Directional recovery: controlled pre-2026 results

No production model promoted. No 2026 records used. Original model and production source remain unchanged.

## Protocol

Evaluation years 2023, 2024 and 2025. For year Y: fit 2020 through Y-2, calibrate Q1 Y-1, audit Q2, select policy H2, freeze before Y. Thirty-minute purge. Actual eligible fitting starts August 2020 because of options availability. All results are retrospective development evidence.

Targets are the same 24-minute first-close-passage labels. Same event candidates, features, Stage2 architecture, eight-policy grid and cooldown. Stage1 study changes only probability mapping or training weights. Stage2 study changes only training weights, reusing existing fold models. The baseline here is refitted for each earlier cutoff, so it is not the current 2020-2024 model evaluated on its own development data.

## Per-window results

| Year | Variant | Events | Events/session | Strict | Resolved | Direction AUC | Opportunities captured |
|---|---|---:|---:|---:|---:|---:|---:|
| 2023 | baseline | 313 | 1.278 | 53.67% | 54.19% | 0.5285 | 51/1680 |
| 2023 | natural_probability | 647 | 2.641 | 50.23% | 52.50% | 0.5285 | 111/1680 |
| 2023 | natural_weighting | 647 | 2.641 | 50.23% | 52.50% | 0.5285 | 111/1680 |
| 2023 | overlap_uniqueness | 321 | 1.310 | 53.58% | 54.60% | 0.5254 | 59/1680 |
| 2023 | recent_half_life | 300 | 1.224 | 53.33% | 54.05% | 0.5252 | 51/1680 |
| 2024 | baseline | 424 | 1.710 | 51.89% | 52.01% | 0.5272 | 59/1899 |
| 2024 | natural_probability | 516 | 2.081 | 51.74% | 52.25% | 0.5272 | 79/1899 |
| 2024 | natural_weighting | 516 | 2.081 | 51.74% | 52.25% | 0.5272 | 79/1899 |
| 2024 | overlap_uniqueness | 408 | 1.645 | 49.75% | 49.88% | 0.5264 | 63/1899 |
| 2024 | recent_half_life | 447 | 1.802 | 51.23% | 51.35% | 0.5313 | 63/1899 |
| 2025 | baseline | 442 | 1.782 | 50.00% | 50.34% | 0.5150 | 61/1796 |
| 2025 | natural_probability | 588 | 2.371 | 45.07% | 45.53% | 0.5150 | 81/1796 |
| 2025 | natural_weighting | 588 | 2.371 | 45.07% | 45.53% | 0.5150 | 81/1796 |
| 2025 | overlap_uniqueness | 413 | 1.665 | 50.85% | 51.22% | 0.5169 | 47/1796 |
| 2025 | recent_half_life | 552 | 2.226 | 50.54% | 51.19% | 0.5150 | 73/1796 |

## Aggregate results

| Variant | Signals | CALL / PUT | Events/session | Strict | Resolved | Capture |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 1179 | 575 / 604 | 1.591 | 51.65% | 51.96% | 171/5375 |
| natural_probability | 1751 | 923 / 828 | 2.363 | 48.94% | 50.06% | 271/5375 |
| natural_weighting | 1751 | 923 / 828 | 2.363 | 48.94% | 50.06% | 271/5375 |
| overlap_uniqueness | 1142 | 557 / 585 | 1.541 | 51.23% | 51.68% | 169/5375 |
| recent_half_life | 1299 | 628 / 671 | 1.753 | 51.42% | 51.90% | 187/5375 |

## Interpretation

Stage1 natural-prior scores are substantially better calibrated, but increased frequency does not create directional information. They fail the unchanged Stage1 balanced-accuracy gate at its fixed 0.5 cutoff and fail directional gates. That gate was not changed. Uniqueness weighting discounts overlapping supervised windows; recency uses a fixed 365-day half-life. Both maintain exactly balanced aggregate class weights. Neither has a repeatable directional advantage.

The opportunity report uses a separate fixed 30-minute, max(0.15%, 3 ATR) target, one-to-one matching and at least 50% remaining target room before first hit. It is not a count of all visually attractive chart moves. Saved per-window results retain missed-event gate attribution.

comparison.json includes per-side precision/recall, signal confusion matrices (actual rows and predicted columns: CALL, PUT, NO_TRADE), direction confusion matrices (PUT, CALL), raw bars versus events, label distributions, zero/one/2-3/>3 session frequencies and paired weekly-bootstrap intervals. Individual results.json files contain complete per-window metrics and unchanged acceptance blocks.

## Limitations and next action

These windows have been used in prior research; multiple comparisons limit inferential confidence. No future blind holdout is available in this study. Do not use inspected 2026 results for tuning. The existing candle/aggregate-option information has not shown a dependable directional edge. The next justified information-source study requires causally timestamped futures order flow or constituent breadth, with an untouched later period. Do not repeat these weighting/calibration experiments hoping for favorable outcomes.

No UI, README or default training/inference behavior was modified. The new isolated research scripts and regression tests preserve reproducibility. Detailed commands, audit receipts and final test outcomes are recorded in entry_ai_progress.md and audit outputs.

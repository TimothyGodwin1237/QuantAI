# Verified chronological comparison

All periods are pre-2026 retrospective development. Acceptance thresholds were unchanged. A genuine future holdout is still required.

| Year | Variant | Events | Per session | Strict precision | Resolved precision | Direction AUC | Capture |
|---|---|---:|---:|---:|---:|---:|---:|
|2023|baseline|313|1.278|53.67%|54.19%|0.5285|51/1680|
|2023|corrected_inputs|405|1.653|52.59%|53.79%|0.5313|70/1680|
|2024|baseline|424|1.710|51.89%|52.01%|0.5272|59/1899|
|2024|corrected_inputs|427|1.722|51.52%|51.64%|0.5262|63/1899|
|2025|baseline|442|1.782|50.00%|50.34%|0.5150|61/1796|
|2025|corrected_inputs|432|1.742|45.83%|46.26%|0.5106|48/1796|

| Variant | Signals | CALL / PUT | Per session | Strict | Resolved | Capture |
|---|---:|---:|---:|---:|---:|---:|
|baseline|1179|575 / 604|1.591|51.65%|51.96%|171/5375|
|corrected_inputs|1264|618 / 646|1.706|49.92%|50.48%|181/5375|

## Uncertainty and interpretation

corrected_inputs: paired weekly 95% interval for pooled strict-precision change [-3.82, 0.50] percentage points. This does not account for all repeated research or establish future confirmation.

comparison.json retains each window and pooled per-class precision/recall, confusion matrices, abstention, daily frequency distribution, zero/one/2–3/>3 session percentages, raw bars versus events, opportunity capture and missed-gate attribution. Full results.json files retain every unchanged acceptance result.

No claim of trading profitability follows from directional correctness. Historical IV delivery latency and the late2025 underlying-volume regime remain unverified source-data limitations.

# Verified chronological comparison

All periods are pre-2026 retrospective development. Acceptance thresholds were unchanged. A genuine future holdout is still required.

| Year | Variant | Events | Per session | Strict precision | Resolved precision | Direction AUC | Capture |
|---|---|---:|---:|---:|---:|---:|---:|
|2023|matched_core|315|1.286|54.60%|55.31%|0.5329|56/1680|
|2023|surface_lag1|414|1.690|54.59%|55.67%|0.5235|78/1680|
|2023|surface_lag3|486|1.984|53.91%|55.04%|0.5264|89/1680|
|2024|matched_core|426|1.718|51.17%|51.29%|0.5215|64/1899|
|2024|surface_lag1|437|1.762|47.83%|47.94%|0.5114|62/1899|
|2024|surface_lag3|449|1.810|48.33%|48.44%|0.5140|64/1899|
|2025|matched_core|421|1.698|50.36%|50.60%|0.5178|52/1796|
|2025|surface_lag1|430|1.734|54.19%|54.57%|0.5108|54/1796|
|2025|surface_lag3|417|1.681|52.28%|52.53%|0.5110|50/1796|

| Variant | Signals | CALL / PUT | Per session | Strict | Resolved | Capture |
|---|---:|---:|---:|---:|---:|---:|
|matched_core|1162|552 / 610|1.568|51.81%|52.12%|172/5375|
|surface_lag1|1281|565 / 716|1.729|52.15%|52.64%|194/5375|
|surface_lag3|1352|613 / 739|1.825|51.55%|52.05%|203/5375|

## Uncertainty and interpretation

surface_lag1: paired weekly 95% interval for pooled strict-precision change [-1.76, 2.50] percentage points. This does not account for all repeated research or establish future confirmation.
surface_lag3: paired weekly 95% interval for pooled strict-precision change [-2.45, 1.94] percentage points. This does not account for all repeated research or establish future confirmation.

comparison.json retains each window and pooled per-class precision/recall, confusion matrices, abstention, daily frequency distribution, zero/one/2–3/>3 session percentages, raw bars versus events, opportunity capture and missed-gate attribution. Full results.json files retain every unchanged acceptance result.

No claim of trading profitability follows from directional correctness. Historical IV delivery latency and the late2025 underlying-volume regime remain unverified source-data limitations.

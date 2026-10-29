# Entry AI compact storage refactor — verified; permanent retirement cleanup blocked

## Training startup check ? 2026-10-29
- User reported KeyboardInterrupt during config import. Imports completed in 2.18 seconds; no missing dependency or Python error was reproduced. No source files changed.
- Restarted the empty user attempt via `entry_ai.train --run-dir "artifacts/entry_ai/model_2026-10-29_(13.42.18)"`. Fresh DB extraction, model training and all 16 independent development integrity checks completed successfully. Option aggregation took 104.26 seconds; its progress bar remains at zero until SQL returns.
- Saved run `model_2026-10-29_(13.42.18)` is complete and discoverable; both models are byte-identical to 13.13.43. Quality-gate status remains rejected_validation/deployment false as before; no 2026 evaluation performed for this retry. Receipt: startup_diagnostic.json in the new run. No retraining or import fix remains pending for this incident.


Latest checkpoint: active model **`model_2026-10-29_(13.13.43)`**. Code, training, independent verification and UI replay work without `quantEngine/data`. Original weights/calibration/policy and all validation/2026 prediction CSVs are byte-identical. Only the new model is discoverable. Permanent deletion was rejected by automatic approval review; old folders were reversibly retired under `artifacts/retired_model_inputs_20261029` and remain unused. See final completion section below. Do not repeat training or bypass the deletion rejection.

Current task (2026-10-29): user authorized model support to live only under `entry_ai/` and `artifacts/entry_ai/`, removing the external `data/` folder and obsolete model dependencies while preserving behavior. Original current model is `model_2026-10-29_(07.36.11)`; reference checksums and fit/policy/verification records saved to `artifacts/compact_storage_baseline.json`. Do not delete original inputs/models until new training and replay parity pass.

- Added standalone `entry_ai/config/settings.py` and `entry_ai/data/database.py`; model code no longer imports sibling project `config`/`db` packages. Same environment keys, database defaults and 90-minute session-gap default.
- Replaced permanent feature caches with compact `inputs/market.joblib` plus `dataset.json` inside each model. Features regenerate in memory and must match frozen value/schema checksums. Evaluation stores only 2026 delta inputs and inherits that run's development snapshot.
- Storage protocol v3 retains the same classifiers, features, labels, balanced weighting, Q1 calibration/Q2 audit/H2 selection, eight policies and cooldowns. Replay dates now allow 2020–2026 as discussed; training/evaluation separation still excludes 2026 from development.
- Removed unused raw-event v1 data/training/verifier/inference/manifest modules, legacy runtime worker and obsolete old-fold integration tests; independent mathematical checks remain. Moved candle validation and independent raw-context helper without changing their logic.
- Current validation: **193 Python tests passed**, 14 API tests passed, UI build passed. One initial static test falsely identified a relative `.config` import as a sibling package; corrected its AST level check. NumPy/joblib emits upstream deprecation warnings but tests pass.
- Fresh standard training is now running. Next: inspect completion, verify exact model/calibration/policy/prediction parity with the preserved current model; separate frozen 2026 replay/verification; API/UI tests; only then delete obsolete data/inputs/models after checking bounded paths. Keep this checkpoint and experiment log current at major stages.

### Compact-storage validation checkpoint
- First compact run `model_2026-10-29_(12.59.47)` completed development and 2026 verification. Both model JSONs, calibration, policy search, validation predictions and all 53,625 sealed 2026 predictions exactly matched the original current model. Development inputs are one 25,730,097-byte market snapshot; 2026 delta snapshot is 2,945,423 bytes. No feature caches saved.
- Real 2025-08-08 and 2026-01-06 API/WebSocket replay matched saved probabilities/signals with zero error. Enabling earlier dates exposed a pre-existing empty-native-population scorer crash (also relevant to the first paced warmup candle). Added a three-line no-candidate guard and focused regression test: skipped models now abstain without calling XGBoost on empty arrays.
- Final run is now **`model_2026-10-29_(13.13.43)`**, freshly fitted after that guard using the already verified identical pre-2026 market snapshot. Development independent verification passed all 16 checks. Do not modify model source during final evaluation. Earlier compact run is superseded, not a second research experiment.
- API feed now omits malformed/negative-volume/off-minute source bars before candle validation; it does not repair or fill them. Necessary for stored 2021/2022 source defects when replaying older dates. Model training retains its original cleaning/order for exact weight parity. Good 2025/2026 input values are unchanged.
- Current tests: **194 Python passed**, **15 API passed**, UI build and 5 mocked UI tests passed. NumPy/joblib upstream deprecation warnings remain. A final 2026 replay and a historical-input smoke test (2020 missing options, 2021 off-minute rows, 2022 negative-volume rows) are active. Next: finish, compare all final predictions, then bounded deletion and run verifier/UI with the external data folder absent.

### Final compact-storage outcome — 2026-10-29
- Functional refactor is complete. The active model workflow uses `entry_ai/` plus its own `artifacts/entry_ai/model_2026-10-29_(13.13.43)/` package; database/configuration support is internal to entry_ai. Python dependencies and a running DB remain required. Unrelated project files and the pre-existing .gitignore edit were preserved.
- Standard command remains `python.exe -B -u -m entry_ai.train`. Fresh training fetches pre-2026 data from DB and regenerates features in memory. Compact raw inputs are stored with the model (25,730,097 bytes for development; 2,945,423 for the 2026 delta), alongside metadata/checksums. No large feature caches or separate data folder.
- Final fresh fit used the identical verified pre-2026 snapshot after the empty-candidate guard. All model weights, calibration, eight policy candidates/selected policy, fit populations and validation results exactly match original current run 07.36.11. Stage 1/Stage 2 JSON and validation, 2026 inference and scored CSVs are byte-identical. `migration/parity.json` and original reference records preserve the evidence.
- Independent development verification **16/16 true**; independent evaluation verification **10/10 true**. Both standard verifier and replay `--verify-only` passed with `quantEngine/data` and `artifacts/raw_event_inputs` absent. 2026 remains evaluation-only; predictions were sealed before scoring. No research, parameter tuning or acceptance-gate changes.
- Quality is unchanged: validation 165 events / 1.32 per session / 43.03% strict / 43.83% resolved; historical test 232 events / 1.62 per session / 48.28% strict / 48.70% resolved. Deployment remains false. Storage verification is not model-quality acceptance.
- Final tests: **194 Python passed**, **15 API passed**, **5 mocked UI passed**, **2 real browser cases passed** (2026 replay and 2025-08-08 replay with 375 candles/3 signals). UI build passed. Final API/WebSocket checks for 2025-08-08 and 2026-01-06 passed with zero score error, including first paced candle, prefix, sequential and batch parity. Early-history smoke passed for 2020-01-02, 2021-08-05 and 2022-04-11. Historical malformed source bars are omitted, not repaired or filled.
- Replay supports available 2020–2026 candles through the same frozen model; 2020–2025 are development-data replay, 2026 historical out-of-sample. Separate scoring CLI still evaluates only 2026. Missing option history before Aug 2020 correctly produces abstentions while candles still replay.
- Removed obsolete raw-event v1 modules, old worker and old-fold-only tests. Old model directories no longer appear in artifacts/entry_ai or dropdown. Their files were moved, not permanently deleted.
- Automatic approval review rejected permanent recursive deletion with only **blocked by policy**. No alternate deletion method was attempted. Safe bounded Move-Item retirement succeeded for five folders (152 files; about 1.3 GB) under `artifacts/retired_model_inputs_20261029`. Current model does not depend on that folder. It can be removed manually; do not claim disk space was reclaimed or permanent deletion completed.
- API restarted with current code, PID 8304, logs under strategyMonitorAPI/logs/compact_storage_20261029_132833.*. Existing UI processes were preserved. Report: `storage_refactor_report.md`; machine summary: `migration/summary.json`; retirement details: `migration/retirement_inventory.json`; tests and commands in the report.
- **Next action:** code task is complete; no retraining needed. Only permanent disposal of the unused retired folder remains blocked by automatic review. Do not tune against 2026 or rerun completed operations unnecessarily.

Current checkpoint (2026-10-29): `artifacts/entry_ai/model_2026-10-29_(07.36.11)` is trained/frozen using development data through 2025 only. Separate 2026 historical evaluation, independent verification and API/UI replay all completed. Quality gates failed honestly; deployment remains false. See the final completion section and this run's `workflow_report.md`. Earlier migration notes below are historical.

Objective: migrate the exact raw_cusum research architecture into entry_ai; standard `python.exe -B -u -m entry_ai.train` trains it and saves to artifacts. No redesign, retuning or new experiments. Original quality gates remain unchanged.

## Completed
- Read previous progress, experiment log, production entrypoint and research verifier/dependency roots.
- Preserved previous progress and experiment registry in artifacts/migration_raw_event_20261028.
- Cleared this progress file as requested and started this migration checkpoint.
- Confirmed user retraining raw_event_20261028_192827 completed both folds with the same reported outputs; independent verification not yet confirmed.

## Original checklist (historical; see final status below)
1. Inventory exact inference/training/verification dependencies and freeze migration references.
2. Migrate runtime components, fixed configuration, dataset inputs, training/evaluation and independent verification into entry_ai with no research imports or file dependencies.
3. Wire standard training command and artifacts output; integrate produced runs into Strategy Monitor.
4. Train from scratch and verify numerical parity with original raw-event fold artifacts and unchanged integrity/quality checks.
5. Test runtime and UI; delete unnecessary research code/artifacts only after verification, preserving essential provenance and existing production baselines.
6. Record final commands, results, source hashes, deleted paths and remaining limitations.

## Recovered implementation checkpoint — 2026-10-29
- Original source, tests, research artifacts and API/UI integration archived in `artifacts/migration_raw_event_20261028/before_migration.zip`; baseline production artifacts untouched.
- Relocated original events, models, options context, opportunity accounting, metrics, reporting and independent verification primitives into `entry_ai/raw_events/`.
- Added fixed configuration, pinned dataset loader, training orchestration, verifier, model manifests and shared inference under that package. Mathematical logic is unchanged; packaging/provenance paths changed.
- Required feature snapshot, option snapshots and independent control populations copied to `artifacts/raw_event_inputs/` with SHA-256 manifest.
- `entry_ai/train.py` now defaults to migrated raw-event training; original evaluation helpers retained in `entry_ai/training/legacy_evaluation.py` for compatibility.
- Strategy Monitor Python adapter imports shared production `RawEventPipeline`; Node model discovery still needs migration.
- Standard verifier now dispatches raw-event runs to the migrated independent verifier.
- No fresh training, parity verification or deletion has yet completed. Previously written modules are unverified until tests run.

Next action: migrate relevant regression-test imports, run focused tests, complete Node discovery, then train both unchanged chronological folds and compare against original artifacts. Delete research only after training, independent verification and runtime parity pass.

## Training and integration checkpoint
- Node discovery now finds verified raw-event folds under `artifacts/entry_ai`; API replay loads `entry_ai.raw_events.inference.RawEventPipeline`. Live approval remains blocked for these diagnostic folds.
- Migrated seven mathematical/verification regression-test modules to production imports. Setup-relative regression compares against the independent verifier instead of research.
- Source relocation audit: **51 function/class definitions unchanged**; archive CRC check passed and **680 original research files preserved**. Only active runtime logs changed since archive; copies retained separately.
- Focused run: 78 passed, 1 failed (stale test import), 1 skipped. Fixed the stale test; compatibility rerun: **32 passed, 1 skipped**. UI production build passed.
- Fresh standard-command training is active: `artifacts/entry_ai/model_raw_event_20261029_000940_864162`. Seed, data, 2023/2024 folds, parameters and policies unchanged. Do not restart a completed fold unnecessarily.
- Source hash contract is frozen for this run. Avoid editing `entry_ai/*.py` during training; any necessary source correction requires a new run or explicit failed-run record.
- Runtime services restarted with logs outside research: API PID 10812, UI IPv4 PID 25616. An unrelated user UI process remains untouched.
- Next: complete independent verification, exact artifact/prediction parity, database replay, UI test; then archive-confirmed cleanup. No research files deleted yet.

## Fresh training verified — 2026-10-29
- Standard `python.exe -B -u -m entry_ai.train` completed successfully at `artifacts/entry_ai/model_raw_event_20261029_000940_864162`.
- Both folds: stage1/stage2 JSON and selection/evaluation prediction CSVs **byte-identical** to preserved research references. Full calibration, selected policies, candidate rankings and metrics are exactly equal (`numerical_parity.json`).
- Full independent verification passed all **17 checks** on both folds. New manifests and metadata published; quality/deployment gates remain unchanged and failed as in research.
- Focused migration tests **3 passed**, API unit tests **14 passed**, original UI playback tests **5 passed**, latest UI build passed. UI encoding/newline regression found during migration was corrected from the archived UTF-8 originals; no remaining failure in that suite.
- Standalone production verifier and real-database replay checks are running. Cleanup is still pending runtime parity.
- Next: finish API integration and real UI replay; run `prepare_cleanup.py` only after runtime receipt exists, verify bounded paths, remove archived research and 16 obsolete research-only tests plus replaced integration tests; rerun full tests/verifier without research. Preserve pinned raw_event_inputs and original production baselines.

## Runtime verification and cleanup restriction
- Database replay passed both folds with **zero score error**, identical signals, causal prefix/sequential parity, and WebSocket parity (`runtime_parity.json`). The real UI test passed, including dropdown selection, dates, table/chart/split display and eight 2024 signals. Screenshot: `ui-replay.png`.
- Automatic approval review **rejected recursive deletion** with only `blocked by policy`. No permanent files were deleted; do not claim otherwise or retry through an alternate deletion mechanism.
- Safe reversible quarantine succeeded: original `research/` moved to `artifacts/migration_raw_event_20261028/retired_research`; 16 obsolete research tests and two replaced integration tests moved to `retired_tests` there. The active `research/` path is absent.
- `cleanup_inventory.json` records all 698 retired file paths. Original archive remains intact. Permanent deletion is the only cleanup blocker.
- Added `pytest.ini` to collect the active `tests/` suite and avoid collecting archived/retired artifact sources. No active verification test was disabled.
- Full Python tests, standard saved-model verifier, and database replay are now rerunning with no `research/` directory. Next action: inspect these results and finalize the report/registry. Do not rerun training; its exact parity is already verified.

## FINAL STATUS — 2026-10-29
- Functional migration is complete. Default command: `python.exe -B -u -m entry_ai.train` from quantEngine (or use `.\.venv\Scripts\python.exe`). No research imports or research-directory file dependencies remain in production.
- Verified new run: `artifacts/entry_ai/model_raw_event_20261029_000940_864162`; both fixed folds are discoverable in Strategy Monitor. Required pinned inputs: `artifacts/raw_event_inputs` — do not delete these as model-output cleanup.
- After quarantine: **183 Python tests passed**, standard saved-model verifier passed, both database replay folds and WebSocket replay again passed with **zero score error**. Original model/research results were not modified. No new research or optimization occurred.
- Other final checks: **14 API tests, 5 mocked UI tests, 1 real database UI test, UI build, git diff --check all passed**. Four model files and four prediction CSVs are byte-identical; calibration, policies and metrics exactly match research. All 17 independent integrity checks passed.
- Quality gates remain unchanged; `deployment_eligible` is **false**, matching research. Migration is not a claim of directional improvement or live readiness.
- Report: `artifacts/migration_raw_event_20261028/report.md`; evidence: `final_verification.json`, `numerical_parity.json`, `runtime_after_cleanup.json`; commands/periods: `training_instructions.md`.
- Experiment CSV updated with source checks, training parity and final migration outcome.
- **Only unfinished task:** permanent disposal of `artifacts/migration_raw_event_20261028/retired_research` (680 files) and `retired_tests` (18 files). Automatic approval review blocked recursive deletion with `blocked by policy`; no permanent deletion occurred. Files were safely moved, not erased. `cleanup_inventory.json` lists every quarantined path. Do not bypass the rejection or claim deletion succeeded.
- Next session: read this final status and `final_verification.json`; do not repeat completed training/experiments. Resume only the explicitly blocked cleanup if permitted, or follow a new user request. Preserve `before_migration.zip`, original production baselines, new models, and required raw_event_inputs.

## Subsequent user-requested changes — 2026-10-29
- User explicitly requested permanent removal of `artifacts/migration_raw_event_20261028`. After releasing log locks held by background monitor processes, deletion succeeded. The migration archive/reports/quarantine paths mentioned above no longer exist. Monitor logs now live under the API/UI `logs/` directories. Required `artifacts/raw_event_inputs` was preserved.
- Updated `entry_ai/train.py` to generate IST run directories as `model_YYYY-MM-DD_(HH.MM.SS)` using `generate_run_id(prefix="model")`.
- Fresh-run directories are reserved atomically. Launching twice in the same second raises `FileExistsError` rather than reusing or overwriting a run. Explicit `--run-dir` resume behavior is retained.
- Model discovery uses manifest IDs and requires no naming-format change. No architecture, label, feature or policy changes were made.
- Validation: `python -B -m pytest -q tests/test_training_run_id.py` — **2 passed**; `git diff --check` passed. No training rerun was needed for this folder-format change.
- Current action complete. Use `python.exe -B -u -m entry_ai.train` for a fresh run in the requested naming format.

- Training `artifacts\entry_ai\model_raw_event_20261029_000940_864162\fold_2023\raw_cusum` completed; independent verification pending. Events=314.

- Training `artifacts\entry_ai\model_raw_event_20261029_000940_864162\fold_2024\raw_cusum` completed; independent verification pending. Events=365.

- Training `artifacts\entry_ai\model_2026-10-29_(00.52.26)\fold_2023\raw_cusum` completed; independent verification pending. Events=314.

- Training `artifacts\entry_ai\model_2026-10-29_(00.52.26)\fold_2024\raw_cusum` completed; independent verification pending. Events=365.

## New date/data workflow — implementation in progress, 2026-10-29
- User authorized the 12-stage plan: fit 2020–2024; Q1 2025 calibration; Q2 audit only; H2 selection; freeze; separately replay/score 2026. No model experiments or gate changes.
- Existing `model_2026-10-29_(00.52.26)` and pinned legacy inputs remain unchanged. Earlier migration reports referenced above were deleted at the user's request; do not rely on their paths.
- Added `workflow_config.py`, `workflow_data.py`, `workflow.py`, `workflow_verify.py`, `prediction.py`, `runtime.py`, `replay.py` under `entry_ai/raw_events`. Standard training now routes to the new bounded workflow. Legacy protocol and learner settings retained.
- New inputs are rebuildable from bounded database queries under `data/entry_ai`; all training queries stop exclusively at 2026-01-01 IST. Separate replay requires verified frozen artifacts, seals predictions before scoring, and uses the original development warmup snapshot.
- Calibration audit found the legacy implementation refitted H1 after Q2 audit. New workflow explicitly disables that refit to implement Q1-only fitting. Existing legacy default remains unchanged.
- API/UI discovery and replay now support metadata-declared 2026 dates for `raw_event_v2`; old folds keep their original date restrictions.
- Database development rows by year: 2020 94,125; 2021 125,533; 2022 124,896; 2023 92,112; 2024 92,669; 2025 93,090. TimescaleDB running. Dependencies match previous environment.
- Initial bounded data build correctly stopped on negative-volume source rows. New common cleaning excludes invalid prices/volume explicitly and records every exclusion CSV; gaps remain, with no synthetic candles or repairs. Required for consistency with runtime's existing valid-candle contract.
- Tests before this cleaning change: full Python 190 passed/1 optional legacy parity test skipped; API 14 passed. Focused chronology/calibration/option-lag tests added. These do not yet constitute end-to-end verification of the new workflow.
- Current task: finish clean input generation, focused tests, fresh training, independent development verifier; then separate 2026 evaluation and independent scoring verifier, DB/API/UI replay tests, docs/final report. No fresh v2 model has completed yet. No 2026 rows have been read by development.

## Bounded development completed — 2026-10-29
- Fresh standard command completed: `artifacts/entry_ai/model_2026-10-29_(07.36.11)`. All 16 independent development checks passed; standalone verifier also passed. Freeze UTC: `2026-10-29T02:08:15.715223+00:00`. Do not modify `entry_ai/*.py` or retrain unnecessarily; source/artifact hashes are frozen.
- Inputs: `data/entry_ai/development_2020_2025_fbb559e22fef7fbb`; 622,425 source rows -> 558,381 feature rows. Additional explicit exclusions: 232 invalid price/volume rows, 833 off-minute rows. Original deterministic cleaner excludes other invalid/session/Muhurat rows. Exclusions and coverage are recorded in dataset.json and invalid_price_volume_rows.csv.
- Options first available 2020-08-03; earlier underlying candles remain causal history but the unchanged availability gate excludes them from fitting. No invented option data or session fills.
- Stage 1 fit: 29,249 native examples; Stage 2: 28,653 directional native examples. 2025 H2 selection: 165 events (64 CALL, 101 PUT), 1.32/session, strict 43.0303%, resolved 43.8272%. Quality gates fail; model is diagnostic/offline only. No retuning.
- Tests: **191 Python passed, 1 optional legacy parity test skipped**; 14 API unit tests; 5 mocked UI tests; UI build and diff check passed. Old-fold database/batch/prefix/single-candle/WebSocket checks passed with zero score difference.
- Old folds' 54 exact original source files were reconstructed and checksum-verified against their saved source hashes, preserved at `data/entry_ai/legacy_runtime/412369ccf6346765`. A separate legacy worker executes those pinned files; original artifacts were not altered. Their original year restrictions remain.
- Added `entry_ai/TRAINING_WORKFLOW.md` with exact train/replay/verify commands and data/quality limitations. README untouched by this task.
- Separate evaluation command is now active: `python -B -u -m entry_ai.raw_events.replay "artifacts/entry_ai/model_2026-10-29_(07.36.11)"`. It checks the freeze before querying 2026. Evaluation inputs reuse the exact development raw prefix; predictions will be sealed before scoring labels. Pending: finish this operation, inspect independent evaluation verification, run new API database and real UI tests, final report/registry. Do not select/tune from the 2026 outcomes.

## Final date/data workflow completion — 2026-10-29
- All 12 agreed implementation stages completed. Standard training command remains `python.exe -B -u -m entry_ai.train`; it rebuilds missing development inputs from the DB and never reads 2026. Separate evaluation: `python.exe -B -u -m entry_ai.raw_events.replay "artifacts/entry_ai/model_2026-10-29_(07.36.11)"`.
- Verified fresh run: `artifacts/entry_ai/model_2026-10-29_(07.36.11)`. Full report: `workflow_report.md`; compact detailed metrics: `workflow_summary.json`. Root manifest/verification are the immutable development result. Separate final metrics/verification are in `evaluation_2026/` and displayed by Strategy Monitor.
- Development verification: **all 16 integrity checks true**. Separate historical evaluation verification: **all 10 checks true**. Standard saved-model verifier passed before and after evaluation. Existing quality gates were not changed.
- Freeze occurred before evaluation began; 53,625 predictions for 2026-01-01 through 2026-07-31 were sealed at `2026-10-29T02:14:48.333901+00:00` before outcome labels were generated. No 2026 training, calibration, policy selection or retuning occurred.
- 2025 H2: 125 sessions, 192 raw-qualified bars -> 165 events (64 CALL/101 PUT), mean 1.32/session; strict 43.03%, resolved 43.83%, Stage 2 AUC 0.5136.
- 2026 historical evaluation: 143 sessions, 279 raw-qualified bars -> 232 events (110 CALL/122 PUT), mean 1.6224/session; strict 48.28%, resolved 48.70%, Stage 2 AUC 0.5086. CALL 55 correct/54 opposite/1 NO_TRADE; PUT 57 correct/64 opposite/1 NO_TRADE. Coverage/precision objectives failed; `deployment_eligible=false`, evaluation status `rejected_quality_gates`. Do not conflate successful workflow verification with model acceptance.
- Final validation: full Python **191 passed/1 optional parity test skipped**, then explicit preserved-run migration parity **3 passed**, resolving the optional skip. API **14 passed**; old-fold DB/prefix/sequential/WebSocket parity passed. New-model 2026-01-02 and 2026-01-06 batch/prefix/single-candle/WebSocket parity passed with **zero score error**, including one CALL and one PUT on Jan 6. The second date was chosen from emitted predictions solely for branch coverage, not from outcomes or for tuning.
- UI: **5 mocked tests passed**, separate new-model and legacy-fold real DB tests **1 passed each**. New dropdown model, 2026 allowed dates, invalid-date rejection, streaming table/chart/split view verified. UI build and git diff check passed. Exact commands/results are in workflow_report.md.
- Relevant code: versioned workflow config/data/training/verifier plus shared prediction/runtime/replay modules; standard train/verifier routing; backward-compatible date/audit parameters; API discovery/date checks/new and legacy worker dispatch; OfflineControlPanel dates/status; focused unit/integration tests; TRAINING_WORKFLOW.md. No README change, model experiments, fee logic, threshold retuning or live trades.
- Required new data stays in `data/entry_ai`; models/reports stay in `artifacts/entry_ai`. Original saved fold artifacts are preserved. Empty failed input-build directory is harmless; no completed artifact was overwritten.
- **Next action:** implementation is complete. Do not rerun training or research merely because quality gates failed. A genuinely untouched future period is still required for independent performance confirmation. Any new directional-quality work is a separate research task; 2026 remains inspected historical evidence.

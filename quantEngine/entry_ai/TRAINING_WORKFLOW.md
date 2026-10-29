# Raw-event chronological development and evaluation

From PowerShell in `D:\QuantAI\quantEngine`:

```powershell
.\.venv\Scripts\python.exe -B -u -m entry_ai.train
```

The command reads only database records from 2020-01-01 through 2025-12-31
(Asia/Kolkata). Inputs are extracted directly from the database. Models are
written to a new `artifacts/entry_ai/model_YYYY-MM-DD_(HH.MM.SS)` folder in IST.
Keep the terminal's exact output path. The command does not evaluate 2026.

| Dates | Use |
|---|---|
| 2020–2024 | Fit the unchanged Stage 1 move and Stage 2 continuation models |
| January–March 2025 | Fit calibration maps |
| April–June 2025 | Audit calibration; no refitting on audit rows |
| July–December 2025 | Select from the unchanged eight confidence policies |
| Available 2026 | Separate frozen historical replay and retrospective scoring |

Boundaries use an exclusive upper bound and a 30-minute supervision purge.
Missing option snapshots prevent candidate eligibility, exactly as before.
Database coverage therefore determines the actual first eligible fitting row;
requesting January 2020 does not invent missing option history.

After training and development verification finish, substitute the saved folder:

```powershell
.\.venv\Scripts\python.exe -B -u -m entry_ai.raw_events.replay "artifacts\entry_ai\MODEL_FOLDER_FROM_TRAINING"
.\.venv\Scripts\python.exe -B -u -m entry_ai.verify_classification_run "artifacts\entry_ai\MODEL_FOLDER_FROM_TRAINING"
```

Replay first verifies frozen hashes. It preserves the original development
warmup, loads 2026 records separately, and uses the same label-free prediction
function as Strategy Monitor. Causal feature transforms can be batched;
confirmation and cooldown remain sequential. Batch/prefix/single-candle parity
is checked with database replay tests.

`evaluation_2026/inference_predictions.csv` is sealed before scoring labels are
computed. `scored_predictions.csv`, `results.json`, and `verification.json` in
that subdirectory contain the retrospective outcomes and independent checks.
The root manifest is the frozen development result; it does not pretend training
has accessed test data. Strategy Monitor reads the separate verified evaluation
report when present. It allows available 2026 dates for these new models, while
the UI can also replay available 2020–2025 dates through the same frozen model.
Performance measured on those development dates is retrospective. UI replay
never refits or calibrates the model. Obsolete model loaders have been removed.

2026 has previously been inspected. These results are historical out-of-sample
evaluation, not an untouched holdout or a claim of profitability/live readiness.
Quality gates are unchanged and reported separately from integrity verification.

The model workflow needs only the `entry_ai/` source package and
`artifacts/entry_ai/` outputs, plus installed Python dependencies and database
credentials. Database/configuration support now lives inside `entry_ai/`.
There is no sibling `data/`, `raw_event_inputs` or legacy-runtime dependency.

Each model stores one compact, checksum-protected `inputs/market.joblib` and
`inputs/dataset.json`. These retain the exact raw inputs needed to reproduce an
independent audit; large generated feature caches are never saved. The 2026
evaluation stores only its incremental market inputs in `evaluation_2026/inputs`
and reuses the run's development snapshot. Features regenerate in memory and
must match frozen value/schema checksums. Ordinary UI replay loads current
historical candle/option prefixes directly from the database.

Deleting the entire artifacts directory is compatible with starting a fresh
training run: it reads 2020–2025 from the database again. Keep a saved model's
artifact folder intact if you want to retain its full reproducible verification.

```text
quantEngine/
  entry_ai/                    # All model and database support code
    requirements.txt           # Reproducible Python dependencies
  artifacts/entry_ai/
    model_YYYY-MM-DD_(HH.MM.SS)/
      stage1.json
      stage2.json
      metadata.json
      manifest.json
      frozen_selection.json
      verification.json
      inputs/                  # One compact raw snapshot plus its manifest
      evaluation_2026/         # Separate frozen predictions, scores and audit
```

An interrupted unchanged training run can resume with `entry_ai.train --run-dir
"artifacts\entry_ai\MODEL_FOLDER"`. Source or input changes require a new run;
completed valid runs are never overwritten. Repeating the replay command checks
completed receipts or resumes its sealed prediction stage without retuning.

cd D:\QuantAI\quantEngine
.\.venv\Scripts\Activate.ps1
.\.venv\Scripts\python.exe -B -u -m entry_ai.train


.\.venv\Scripts\python.exe -B -m entry_ai.train --direction-architecture continuation

training_config.py => to change the dates


Prompt 1 — Multi-Session Reliability and Recovery - Prompt at last

## Multi-Session Reliability and Recovery

This project may span multiple Codex sessions over several days due to usage limits.

Treat the local repository state, saved model artifacts, experiment records, and progress checkpoints as the authoritative source of truth.

1. Preserve the original baseline model, predictions, and verification artifacts without modification.
2. Save each new experiment under a unique identifier and separate local output directory.
3. Maintain `entry_ai_progress.md` after every major completed stage.
4. Maintain `entry_ai_experiments.csv` containing experiment IDs, configurations, dataset periods, metrics, statuses, and artifact paths.
5. Record random seeds, dependency versions, configuration hashes, and relevant source-code versions when available.
6. Before continuing after an interruption, inspect the local source-code changes, progress checkpoint, experiment log, and saved outputs.
7. Verify that previous experiments actually completed successfully before relying on their results.
8. Never overwrite valid results or rerun expensive training unnecessarily.
9. Record the exact next action, relevant commands, current experiment status, and any remaining blockers.
10. Preserve existing verification criteria, chronological data separation, and all integrity checks.
11. Keep all checkpoints and experiment records within the local project workspace.
12. Never assume partially written files or incomplete artifacts indicate successful training or verification.

If the previous conversation context becomes incomplete, reconstruct the project state from local source files, saved artifacts, experiment records, and progress checkpoints.

Do not modify the README.

Prioritize reliable, reproducible, multi-session execution over reproducing the previous agent's exact reasoning.



Prompt 2 — Use after every five-hour usage reset

Continue the previous task autonomously from the last verified checkpoint.

Before starting:

1. Read `entry_ai_progress.md` and `entry_ai_experiments.csv` to understand completed work, current progress, experiment results, and pending tasks.
2. Review the original instructions, current workspace, modified files, saved artifacts, and relevant logs.
3. Verify previously completed operations and identify the exact next unfinished task.
4. Resume without unnecessarily repeating completed work, experiments, or training.
5. If an operation was interrupted, resume from a valid checkpoint when possible; otherwise restart only that incomplete operation.
6. Preserve all original requirements, constraints, validation checks, and existing verified results.
7. Continue autonomously, making evidence-supported decisions and implementing necessary changes.
8. Update both progress files after each major stage, recording results, modifications, and the next action.
9. Do not overwrite valid artifacts, modify unrelated files, or weaken existing verification safeguards.
10. Continue until the task is completed or a genuine blocker prevents further progress.

If previous conversation context is missing, reconstruct the project state from the workspace and progress files rather than making assumptions.

At the end, summarize completed work, changes made, verification results, remaining tasks, and limitations.

**Priority: Reliable continuation, preserving previous progress, avoiding unnecessary repetition, and completing the original task.**
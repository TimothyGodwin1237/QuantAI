"""Train the fixed raw-event continuation architecture into artifacts/entry_ai."""
import argparse
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from entry_ai.artifacts import ROOT
from entry_ai.training.legacy_evaluation import evaluate, partition_positions, validation_timeline


def generate_run_id(prefix="model"):
    now = datetime.now(ZoneInfo("Asia/Kolkata"))
    return f"{prefix}_{now:%Y-%m-%d}_({now:%H.%M.%S})"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-dir', type=Path, help='Resume an unchanged incomplete run under artifacts/entry_ai')
    args = parser.parse_args()
    directory = args.run_dir or ROOT/'artifacts/entry_ai'/generate_run_id()
    if args.run_dir is None:
        # Reserve a fresh directory atomically; a same-second launch must never
        # silently resume or overwrite another training run.
        directory.mkdir(parents=True, exist_ok=False)
    from entry_ai.raw_events.workflow import run, publish
    from entry_ai.raw_events.workflow_verify import verify
    print(f'Training started. Output: {directory}', flush=True)
    run(directory)
    receipt = verify(directory)
    publish(directory, receipt)
    print(f'Training complete. Verification passed: {receipt["verification_passed"]}. Artifacts: {directory}', flush=True)

if __name__ == '__main__':
    main()

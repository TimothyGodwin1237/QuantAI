"""Date-only production protocol. Mathematical model settings remain fixed."""
from copy import deepcopy
from entry_ai.artifacts import ROOT
from .config import PROTOCOL as BASE_PROTOCOL

DATA_ROOT = ROOT / 'artifacts/entry_ai'
START = '2020-01-01'
CUTOFF = '2026-01-01'
EVALUATION_END = '2027-01-01'
PROTOCOL = deepcopy(BASE_PROTOCOL)
PROTOCOL.update(
    version='raw_event_development_v3', storage='compact_model_inputs_v1', evaluation_years=[],
    fit='2020-01-01 through 2024-12-31',
    calibration='2025 Q1 mapping fit; 2025 Q2 audit only; no H1 refit',
    policy_selection='2025 H2 only; frozen before evaluation',
    evaluation='Separate frozen 2026 historical replay, scored after predictions are sealed',
    periods={'fit': [START, '2025-01-01'], 'cal': ['2025-01-01', '2025-07-01'],
             'selection': ['2025-07-01', CUTOFF]},
    development_start=START, development_stop_exclusive=CUTOFF,
    replay_start=CUTOFF, replay_stop_exclusive=EVALUATION_END,
    purge_minutes=30, calibration_refit_on_audit=False,
    data_contract='Bounded database candles and lagged paired option snapshots; no forward fill or synthetic candles.',
    test_2026='Never read by training. Separate replay requires a verified frozen model. Previously inspected; not blind.',
)

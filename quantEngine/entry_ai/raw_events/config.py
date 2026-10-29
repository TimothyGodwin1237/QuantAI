"""Shared fixed raw-event labels, learners and confidence-policy settings."""
from dataclasses import asdict
from entry_ai.labeling.breakout import BreakoutConfig
from .models import PARAMS, STAGE2_PARAMS

LABEL = BreakoutConfig(horizon=24, lookback=5, minimum_move=.0004,
                      atr_multiple=1., minimum_efficiency=.3, outcome='first_passage')
PROTOCOL = {
    'version': 'raw_event_production_v1', 'architecture': 'raw_cusum', 'seed': 42,
    'evaluation_years': [], 'variants': ['raw_cusum'],
    'primary_label': asdict(LABEL),
    'stage1_parameters': PARAMS, 'stage2_parameters': STAGE2_PARAMS,
    'fit': '2020-08-03 to end Y-2',
    'calibration': 'H1 Y-1; Jan-Mar map, Apr-Jun audit, 30min purge',
    'policy_selection': 'H2 Y-1 only',
    'evaluation': 'Y; historical development evaluation, not untouched',
    'candidate_population': 'raw_cusum; no pre-model lock; final emitted-signal cooldown unchanged',
    'policy_grid': {'move_threshold': [.5, .6], 'side_quantile': [0., .5, .75, .9],
                    'side_floor': .55, 'minimum_margin': .1, 'cooldown': 24, 'confirmation': 1},
    'data_contract': 'Causal candles and lagged paired option snapshots; options availability gates every candidate.',
    'test_2026': 'Excluded. No changes to chronological periods during migration.',
}

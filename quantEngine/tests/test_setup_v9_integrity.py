from dataclasses import asdict, replace

import numpy as np
import pandas as pd
import pytest

from entry_ai.config.training_config import TrainingConfig
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions, select_confidence_policy
from entry_ai.decision.setup_events import setup_event_mask
from entry_ai.features.classification import DIRECTION_FEATURES
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.verify_classification_run import independent_decisions, independent_setup_mask, verify_calibration
from test_setup_policy import setup_context


def test_geometry_grid_and_signed_inputs_are_restricted():
    grid = TrainingConfig().label_candidates
    assert len(grid) == 64
    assert {x['outcome'] for x in grid} == {'first_passage'}
    assert {x['atr_multiple'] for x in grid} == {1., 1.25, 1.5, 1.75}
    assert {x['minimum_move'] for x in grid} == {.0004, .0005, .0006, .0008}
    assert {x['horizon'] for x in grid} == {16, 20, 24, 30}
    assert not {'structure_streak_signed', 'body_dominance_15m', 'htf_alignment_signed'} & set(DIRECTION_FEATURES)
    assert {'fresh_breakout_signed', 'room_to_barrier_signed', 'wick_absorption_signed',
            'return_consistency_signed'} <= set(DIRECTION_FEATURES)


def test_exhaustion_scalar_and_vector_replay_match_at_bounds():
    context = setup_context([0, 1, 0, 1, 0, 1])
    context['vwap_atr'] = np.array([6., -6., 6.001, -6.001, 1., -1.])
    context['candle_streak_signed'] = np.array([6., -6., 1., -1., 7., np.nan])
    rule = dict(minimum_strength=.75, max_extension_from_vwap_atr=6., max_consecutive_bars=6)
    expected = [True, True, False, False, False, False]
    np.testing.assert_array_equal(setup_event_mask(context, **rule), expected)
    np.testing.assert_array_equal(independent_setup_mask(context, rule), expected)
    policy = ConfidencePolicy(.55, .6, .6, .1, 1, direction_source='price_action',
        require_setup_event=True, max_extension_from_vwap_atr=6., max_consecutive_bars=6)
    args = ([.9]*6, [.9,.1,.9,.1,.9,.1], np.arange(6), np.arange(6))
    np.testing.assert_array_equal(confidence_decisions(*args, policy, context=context),
                                  independent_decisions(*args, asdict(policy), context))
    for implementation in [lambda x: setup_event_mask(x, **rule), lambda x: independent_setup_mask(x, rule)]:
        with pytest.raises(ValueError):
            implementation({k:v for k,v in context.items() if k != 'vwap_atr'})


def test_threshold_quantiles_use_each_setup_direction_not_outcomes():
    sides = np.repeat([0, 1], 60)
    context = setup_context(sides)
    call = np.r_[np.linspace(.55,.85,60), np.linspace(.05,.25,60)]
    selected = select_confidence_policy(sides, np.full(120,.9), call, np.arange(120), np.arange(120),
                                        20, profile='setup_sniper', context=context)
    search = selected['search']
    assert search['quantile_population_counts'] == {'move':120,'call':60,'put':60}
    for name, scores in [('call',call[:60]),('put',1-call[60:])]:
        expected = np.unique(np.r_[.55, np.maximum(.55,np.quantile(scores,search['quantiles'][name]))])
        np.testing.assert_allclose(search['threshold_grids'][name], expected)
        assert .995 in search['quantiles'][name]


def test_balanced_offset_is_reserve_only_rank_preserving_and_independently_reproduced(monkeypatch):
    import entry_ai.verify_classification_run as verifier
    size = 600
    frame = pd.DataFrame(setup_context(np.arange(size)%2))
    frame['timestamp'] = pd.DatetimeIndex(np.r_[
        pd.date_range('2024-01-05T04:00Z',periods=300,freq='min'),
        pd.date_range('2024-07-05T04:00Z',periods=300,freq='min')])
    frame['session_minute'] = 60
    frame['score'] = np.linspace(.30,.65,size)
    labels = np.resize([0,1,1,2,0,1],size)
    class Booster:
        def predict_proba(self, values):
            p = values.score.to_numpy()
            return np.column_stack([1-p,p])
    model = EntryClassifiers()
    model.trigger_conditioned = True
    model.setup_rule = {'minimum_strength':.75}
    model.move_features = model.direction_features = ['score']
    model.model_input_features = ['score']
    model.stage1 = model.stage2 = Booster()
    model.calibrate(frame, labels,TrainingConfig().labels.horizon)
    mapping = model.calibration['stage2']
    assert mapping['method'] == 'balanced_logit_offset'
    assert mapping['slope'] == 1.
    assert mapping['mapped_balanced_mean'] == pytest.approx(.5,abs=1e-12)
    probabilities = model.predict_scores(frame)[1]
    assert (np.diff(probabilities)>0).all()
    monkeypatch.setattr(verifier,'independent_labels',lambda *args:labels)
    assert verify_calibration(model,frame,pd.Series(np.zeros(size)),np.arange(size),TrainingConfig())
    frame['timestamp'] = frame.timestamp + pd.DateOffset(years=1)
    with pytest.raises(ValueError,match='2024'):
        model.calibrate(frame,labels)

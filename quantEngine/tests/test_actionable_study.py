import numpy as np
import pandas as pd
import pytest
from entry_ai.raw_events.models import policy_candidates, selection_rank, calibrate
from entry_ai.raw_events.core import periods


def test_directional_quantiles_use_separate_causal_populations():
    side=np.r_[np.zeros(40),np.ones(40),np.full(10,2)]
    call=np.r_[np.linspace(.6,.8,40),np.linspace(.1,.3,40),np.full(10,.999)]
    context=pd.DataFrame({'price_action_side':side})
    candidates=policy_candidates(np.ones(90),call,side!=2,context,False)
    assert len(candidates)==8
    q=candidates[3]['policy']
    assert q['call_threshold']==pytest.approx(.78)
    assert q['put_threshold']==pytest.approx(.88)
    assert q['minimum_direction_margin']==.1 and q['cooldown_bars']==24


def test_tiny_perfect_sample_cannot_outrank_supported_diagnostic():
    tiny={'signal_count':5,'signal_counts':{'CALL':3,'PUT':2},'resolved_signal_count':5,
          'strict_directional_precision':1.,'resolved_directional_precision':1.,'strict_precision_wilson_95':[.56,1.]}
    supported=dict(tiny,signal_count=250,signal_counts={'CALL':125,'PUT':125},resolved_signal_count=220,
                   strict_directional_precision=.5,resolved_directional_precision=.57,strict_precision_wilson_95=[.43,.57])
    assert selection_rank(supported,100)>selection_rank(tiny,100)
    assert not selection_rank(supported,100)[0]


def test_calibration_rejects_test_period_and_boundary_crossing():
    for start in ('2026-01-01T04:00Z','2023-06-30T18:10Z'):
        with pytest.raises(ValueError):
            calibrate(np.full(4,.5),np.array([0,1,0,1]),pd.date_range(start,periods=4,freq='min'),'stage2')


def test_chronological_parts_embargo_fit_and_cal_but_keep_replay_tail():
    stamps=pd.to_datetime(['2021-12-31T18:20Z','2022-01-01T04:00Z','2022-06-30T18:20Z',
                          '2022-07-01T04:00Z','2022-12-31T18:20Z','2023-01-01T04:00Z'],utc=True)
    parts,_=periods(pd.DataFrame({'timestamp':stamps}),np.ones(6,bool),2023)
    assert len(parts['fit'])==0
    np.testing.assert_array_equal(parts['cal'],[1])
    np.testing.assert_array_equal(parts['selection'],[3,4])
    np.testing.assert_array_equal(parts['evaluation'],[5])

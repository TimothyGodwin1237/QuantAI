import numpy as np
import pandas as pd
import pytest
from research.directional_recovery_20261029.run_weights import balanced_event_weights


def times(n):
    return pd.date_range('2024-01-01',periods=n,freq='min',tz='Asia/Kolkata')


def test_overlap_uniqueness_matches_explicit_training_concurrency():
    positions=np.array([0,1,2,10,11,20]);targets=np.array([0,1,0,1,0,1])
    weights,raw=balanced_event_weights(positions,targets,times(6),mode='overlap_uniqueness',horizon=3)
    windows=[set(range(int(p)+1,int(p)+4)) for p in positions]
    expected=[np.mean([1/sum(t in w for w in windows) for t in window]) for window in windows]
    np.testing.assert_allclose(raw,expected)
    for side in (0,1):assert weights[targets==side].sum()==pytest.approx(3.)
    assert raw[-1]==pytest.approx(1.)


def test_recency_depends_only_on_training_window_end_and_half_life():
    stamps=pd.DatetimeIndex(['2023-01-01','2024-01-01','2024-01-02'],tz='Asia/Kolkata')
    weights,raw=balanced_event_weights(np.array([1,4,9]),np.array([0,1,0]),stamps,mode='recent_half_life')
    assert raw[1]/raw[0]==pytest.approx(2.)
    assert raw[-1]==1.
    assert weights[[0,2]].sum()==pytest.approx(1.5)
    assert weights[1]==pytest.approx(1.5)


def test_uniqueness_is_invariant_to_absolute_position_origin():
    p=np.array([0,3,5,15]);y=np.array([0,1,0,1])
    a=balanced_event_weights(p,y,times(4),mode='overlap_uniqueness')
    b=balanced_event_weights(p+10000,y,times(4),mode='overlap_uniqueness')
    for x,z in zip(a,b):np.testing.assert_array_equal(x,z)


@pytest.mark.parametrize('mode',['overlap_uniqueness','recent_half_life'])
def test_training_weights_reject_inspected_2026(mode):
    with pytest.raises(ValueError):
        balanced_event_weights(np.array([1,2]),np.array([0,1]),pd.date_range('2026-01-01',periods=2,tz='Asia/Kolkata'),mode=mode)

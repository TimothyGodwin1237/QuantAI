from dataclasses import asdict

import numpy as np
import pandas as pd
import pytest

from entry_ai.decision.classification_policy import ConfidencePolicy
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.features.setup_relative import SETUP_RELATIVE_SOURCE_FEATURES
from entry_ai.raw_events.independent import independent_cusum, independent_policy
from entry_ai.raw_events.independent import raw_context


def synthetic_events():
    size=120
    names=set(MODEL_INPUT_FEATURES)|set(SETUP_RELATIVE_SOURCE_FEATURES)
    frame=pd.DataFrame({name:np.full(size,.001) for name in names})
    frame['timestamp']=pd.date_range('2024-01-02 03:45',periods=size,freq='min',tz='UTC')
    frame['close']=100*np.power(1.0004,np.arange(size))
    frame['atr_pct']=.0001
    frame['session_minute']=np.arange(size)
    options=pd.DataFrame({'option_context_available':np.ones(size,bool)})
    options.loc[30,'option_context_available']=False
    available=(np.arange(size)>=15)&options.option_context_available.to_numpy()
    return frame,options,available


def test_raw_population_retains_rejected_spaced_lock_opportunities():
    frame,options,available=synthetic_events()
    raw,spaced=independent_cusum(frame)
    context,relative,native,population=raw_context(frame,options,available,raw)
    assert len(relative.columns)==17
    assert native[15] and raw[15]==0 and spaced[15]==2
    assert native.sum()>np.sum((spaced!=2)&available)
    assert not native[30] and context.price_action_side.iloc[30]==2
    assert population['event_trigger'][30] and not population['options_available'][30]
    assert np.all(context.price_action_side.to_numpy()[~native]==2)


def test_raw_training_examples_do_not_become_duplicate_actionable_signals():
    frame,options,available=synthetic_events()
    raw,_=independent_cusum(frame)
    context,_,native,_=raw_context(frame,options,available,raw)
    policy=ConfidencePolicy(.5,.55,.55,minimum_direction_margin=.1,cooldown_bars=24,
        reversal_cooldown_bars=24,confirmation_bars=1,direction_source='price_action')
    move=np.where(native,.8,0.);call=np.where(native,.8,.5)
    qualified,prediction,_=independent_policy(move,call,np.arange(len(frame)),np.zeros(len(frame),int),asdict(policy),context)
    events=np.flatnonzero(prediction!=2)
    assert np.sum(qualified!=2)==native.sum()
    assert len(events)<native.sum() and events[0]==15
    assert np.all(np.diff(events)>=24)
    assert 30 not in events


def test_fixed_protocol_excludes_2026_development_and_unplanned_variants():
    from entry_ai.raw_events.workflow_config import PROTOCOL
    assert PROTOCOL['development_stop_exclusive']=='2026-01-01'
    assert PROTOCOL['evaluation_years']==[]
    assert PROTOCOL['variants']==['raw_cusum']
    assert PROTOCOL['periods']['fit'][1]=='2025-01-01'

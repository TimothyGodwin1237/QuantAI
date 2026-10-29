import numpy as np
import pandas as pd

from entry_ai.evaluation.actionable import actionable_metrics
from entry_ai.raw_events.events import cusum_events, expansion_labels
from entry_ai.raw_events.independent import (
    independent_cusum, independent_deduplicate, independent_expansion, independent_frequency, independent_options_context,
    independent_policy, independent_calibration, independent_opportunities, subset_check,
)


def frame():
    times = pd.date_range('2024-01-02 03:45', periods=120, freq='min', tz='UTC')
    return pd.DataFrame({'timestamp': times, 'close': 100 + np.sin(np.arange(120) / 8), 'atr_pct': .0008})


def test_independent_cusum_matches_prior_atr_and_future_prefix_invariance():
    data = frame()
    expected = cusum_events(data)
    for actual, wanted in zip(independent_cusum(data), expected):
        np.testing.assert_array_equal(actual, wanted)
    first = independent_cusum(data.iloc[:60])
    for prefix, full in zip(first, independent_cusum(data)):
        np.testing.assert_array_equal(prefix, full[:60])
    perturbed = data.copy()
    perturbed.loc[60:, 'close'] *= 2
    for before, after in zip(first, independent_cusum(perturbed)):
        np.testing.assert_array_equal(before, after[:60])


def test_independent_cusum_resets_actual_gaps_and_invalid_prior_atr():
    data = frame().drop(index=30).reset_index(drop=True)
    data.loc[40, 'atr_pct'] = np.nan
    for actual, wanted in zip(independent_cusum(data), cusum_events(data)):
        np.testing.assert_array_equal(actual, wanted)


def test_independent_expansion_matches_primary_separate_auxiliary_target():
    data = frame()
    sessions = pd.Series(np.zeros(len(data),dtype=int))
    np.testing.assert_array_equal(independent_expansion(data,sessions), expansion_labels(data,sessions))
    changed=data.copy()
    changed.loc[60,'close']=np.nan
    np.testing.assert_array_equal(independent_expansion(changed,sessions), expansion_labels(changed,sessions))


def test_independent_frequency_preserves_zero_warmup_day_and_overlapping_opposite():
    exposure = pd.date_range('2024-01-02 03:45',periods=60,freq='min',tz='UTC').append(
        pd.date_range('2024-01-03 03:45',periods=60,freq='min',tz='UTC'))
    times = exposure[60:]
    pred = np.full(len(times),2,dtype=int)
    pred[[0,1,23,24,25,48]]=[0,1,0,1,0,0]
    raw=pred.copy()
    actual=independent_frequency(times,pred,raw,exposure)
    expected=actionable_metrics(times,pred,horizon_bars=24,raw_qualified_decisions=raw,exposure_timestamps=exposure)
    for key,value in actual.items():
        assert value == expected[key],key
    assert actual['actionable_event_count']==3 and actual['session_categories']['zero']==1
    np.testing.assert_array_equal(independent_deduplicate(times,pred)[[0,1,23,24,25,48]],[0,2,2,1,2,0])


def test_independent_expansion_rejects_cross_session_and_missing_minute_horizons():
    data=frame().drop(index=30).reset_index(drop=True)
    sessions=pd.Series((np.arange(len(data))>=50).astype(int))
    labels=independent_expansion(data,sessions)
    assert labels[5] == -1 and labels[30] == -1
    np.testing.assert_array_equal(labels,expansion_labels(data,sessions))


def test_independent_option_lag_rejects_invalid_latest_snapshot_without_fallback():
    from entry_ai.raw_events.options_context import finalize_snapshots, align_options_context
    sources=pd.to_datetime(['2024-01-02T03:45:00Z','2024-01-02T03:47:00Z','2024-01-03T03:45:00Z'],utc=True)
    snapshots=pd.DataFrame(dict(timestamp=sources,expiry_date='2024-01-04',selected_rows=22,
        call_rows=11,put_rows=11,strike_count=11,paired_strikes=11,valid_rows=[22,21,22],
        call_volume=300.,put_volume=100.,call_oi=100.,put_oi=200.,call_body_mean=.1,put_body_mean=-.05))
    snapshots=finalize_snapshots(snapshots)
    targets=pd.to_datetime(['2024-01-02T03:45:00Z','2024-01-02T03:46:00Z','2024-01-02T03:47:00Z',
        '2024-01-02T03:48:00Z','2024-01-02T03:49:00Z','2024-01-02T03:50:00Z','2024-01-03T03:45:00Z'],utc=True)
    actual=independent_options_context(targets,snapshots)
    expected=align_options_context(targets,snapshots)
    pd.testing.assert_frame_equal(actual,expected)
    assert actual.option_context_available.tolist()==[False,True,True,False,False,False,False]


def policy_context():
    data=frame()
    data['price_action_side']=np.where(np.arange(len(data))%7<4,0,1)
    data['price_action_strength']=1.
    sign=np.where(data.price_action_side==0,1.,-1.)
    for name in ['structural_trend_5m','structural_trend_15m','structural_vwap_15m','structural_vwap_slope_15m']:
        data[name]=sign
    data['session_minute']=np.arange(len(data))
    data['vwap_atr']=sign
    data['candle_streak_signed']=sign
    return data


def test_independent_policy_trace_matches_stateful_production_path():
    from dataclasses import asdict
    from entry_ai.decision.classification_policy import ConfidencePolicy,confidence_decisions
    context=policy_context()
    context.loc[20:27,'vwap_atr']=10
    p=ConfidencePolicy(.5,.55,.55,minimum_direction_margin=.1,cooldown_bars=24,reversal_cooldown_bars=24,
        confirmation_bars=2,direction_source='price_action',minimum_price_strength=.75,
        require_setup_event=True,require_structural_alignment=True,block_chop_windows=True,
        max_extension_from_vwap_atr=6.,max_consecutive_bars=6)
    move=np.full(len(context),.7);call=np.where(context.price_action_side==0,.8,.2)
    positions=np.arange(len(context));sessions=np.zeros(len(context),int)
    prediction,_,trace=confidence_decisions(move,call,positions,sessions,p,context=context,return_trace=True)
    raw,independent,rebuilt=independent_policy(move,call,positions,sessions,asdict(p),context)
    np.testing.assert_array_equal(independent,prediction)
    np.testing.assert_array_equal(raw,trace['raw_qualified_decisions'])
    for name,value in rebuilt['gate_masks'].items():np.testing.assert_array_equal(value,trace['gate_masks'][name])
    for name in ('confirmation','cooldown'):np.testing.assert_array_equal(rebuilt[name],trace[name]['passed'])
    assert rebuilt['ordered_funnel']==trace['ordered_funnel']


def test_independent_calibration_rebuilds_audited_h1_maps():
    from entry_ai.raw_events.models import calibrate
    rng=np.random.default_rng(42)
    timestamps=pd.date_range('2022-01-01',periods=720,freq='6h',tz='Asia/Kolkata')
    labels=(rng.random(720)>.65).astype(int)
    scores=np.clip(.25+.2*labels+rng.normal(0,.1,720),.01,.99)
    for stage in ('stage1','stage2'):
        subset_check(calibrate(scores,labels,timestamps,stage),independent_calibration(scores,labels,timestamps,stage))


def test_independent_unique_opportunity_ledger_and_vetoes():
    from dataclasses import asdict
    from entry_ai.decision.classification_policy import ConfidencePolicy
    from entry_ai.raw_events.reporting import evaluate
    data=policy_context()
    data['close']=100+np.arange(len(data))*.015
    data['atr_pct']=.0005
    data['price_action_side']=0
    sessions=pd.Series(np.zeros(len(data),int));positions=np.arange(len(data))
    labels=np.zeros(len(data),int);labels[-24:]=-1
    p=ConfidencePolicy(.5,.55,.55,minimum_direction_margin=.1,cooldown_bars=24,
        reversal_cooldown_bars=24,direction_source='price_action',minimum_price_strength=.75)
    move=np.full(len(data),.7);call=np.full(len(data),.8)
    report,saved,_=evaluate(data,sessions,positions,labels,move,call,p,data,
        exposure_positions=positions,native_mask=np.ones(len(data),bool))
    _,pred,trace=independent_policy(move,call,positions,sessions,asdict(p),data)
    events=independent_deduplicate(data.timestamp,pred)
    rebuilt=independent_opportunities(data,sessions,positions,labels,events,data.price_action_side.to_numpy(),trace)
    subset_check(report['opportunities'],rebuilt)
    assert len({r['matched_signal_position'] for r in rebuilt['events'] if r['captured']})==rebuilt['captured']

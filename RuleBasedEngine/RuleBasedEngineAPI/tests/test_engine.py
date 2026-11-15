import numpy as np
import pandas as pd
import pytest

from app.analytics import summary
from app.engine import RuleState,adx,aggregate,decide,generate,indicators,score,wilder
from app.schemas import Rules
from conftest import candles


@pytest.mark.parametrize('tf',[1,3,5,10,15,30])
def test_session_alignment_and_complete_only(tf):
    raw=candles(2);c=Rules(entry_timeframe=f'{tf}m');bars,q=aggregate(raw,c)
    assert len(bars)==2*(375//tf)
    local=bars.timestamp.dt.tz_convert('Asia/Kolkata');assert ((local.dt.hour*60+local.dt.minute-555)%tf==0).all()
    first=bars.iloc[0];assert first.open==raw.iloc[0].open and first.high==raw.iloc[:tf].high.max()
    assert first.close==raw.iloc[tf-1].close and first.volume==100*tf
    observed=raw.iloc[tf-1].timestamp
    early,_=aggregate(raw,c,observed);assert early.empty if tf>1 else len(early)==0


def test_missing_minutes_invalid_volume_never_forward_fill():
    raw=candles(1);raw=raw.drop(index=2);bars,q=aggregate(raw,Rules(entry_timeframe='5m'))
    assert not bars.iloc[0].complete and pd.isna(bars.iloc[0].close) and bars.iloc[0].missing_minutes==1
    raw=candles(1);raw.loc[0,'volume']=-1
    bars,_=aggregate(raw,Rules(entry_timeframe='5m'));assert pd.isna(bars.iloc[0].volume) and bars.iloc[0].complete
    with pytest.raises(ValueError,match='Duplicate'):aggregate(pd.concat([raw,raw.iloc[:1]]),Rules())
    raw=candles(1).drop(index=range(10,15));bars,_=aggregate(raw,Rules(entry_timeframe='5m'))
    assert len(bars)==75 and not bars.iloc[2].complete and bars.iloc[2].missing_minutes==5


def test_missing_entire_bucket_resets_warmup_and_no_cross_day_aggregation():
    raw=candles(2).drop(index=range(100,105));config=Rules(entry_timeframe='5m',ema_fast=2,ema_slow=3,adx_period=2)
    bars,_=aggregate(raw,config);out=indicators(bars,config)
    assert not out.iloc[20].complete and pd.isna(out.iloc[21].ema_slow)
    assert out.iloc[0].timestamp.tzinfo is not None


def test_wilder_seed_and_ema_exact_arithmetic():
    np.testing.assert_allclose(wilder([1,2,3,4,5],3)[2:],[2,8/3,31/9])
    raw=candles(1);c=Rules(entry_timeframe='1m',ema_fast=2,ema_slow=3,adx_period=2)
    bars,_=aggregate(raw,c);out=indicators(bars,c)
    expected=bars.close.ewm(span=2,adjust=False,min_periods=2).mean();np.testing.assert_allclose(out.ema_fast,expected,equal_nan=True)
    rising=np.arange(100.)+100
    a=adx(rising+1,rising-1,rising,14)
    assert np.isnan(a[:27]).all();np.testing.assert_allclose(a[27:],100.)
    flat=np.ones(60)*100;assert (adx(flat,flat,flat,14)[27:]==0).all()


def rule_row(**values):
    from test_v2 import row
    return row(**values)


def test_overlap_and_session_end_use_no_future_data():
    c=Rules(prediction_horizon_minutes=10);state=RuleState()
    assert decide(rule_row(),c,state)[0]=='CALL'
    assert 'OVERLAPPING_PREDICTION' in decide(rule_row(as_of=pd.Timestamp('2025-01-02 10:05',tz='Asia/Kolkata')),c,state)[1]
    assert decide(rule_row(as_of=pd.Timestamp('2025-01-02 10:10',tz='Asia/Kolkata')),c,state)[0]=='CALL'
    assert 'HORIZON_INSIDE_SESSION' in decide(rule_row(as_of=pd.Timestamp('2025-01-02 15:25',tz='Asia/Kolkata')),c,RuleState())[1]


def test_shorter_overlapping_configuration_cannot_erase_older_active_horizon():
    state=RuleState(pd.Timestamp('2025-01-02 10:30',tz='Asia/Kolkata'))
    assert decide(rule_row(),Rules(prediction_horizon_minutes=1,allow_overlapping_predictions=True),state)[0]=='CALL'
    assert state.active_until==pd.Timestamp('2025-01-02 10:30',tz='Asia/Kolkata')
    assert 'OVERLAPPING_PREDICTION' in decide(rule_row(as_of=pd.Timestamp('2025-01-02 10:10',tz='Asia/Kolkata')),Rules(),state)[1]


def test_holiday_absence_creates_no_market_candles():
    raw=candles(3)
    # Delete the complete middle observed day; no price/day may be invented.
    day=raw.timestamp.dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d')
    removed=sorted(day.unique())[1]
    raw=raw.loc[day!=removed]
    bars,_=aggregate(raw,Rules(entry_timeframe='15m'))
    assert removed not in set(bars.session) and len(bars)==50


@pytest.mark.parametrize('horizon',[1,3,5,10,15,30])
def test_exact_horizon_and_missing_unchanged(horizon):
    raw=candles(1);decision=raw.iloc[60].timestamp
    r={'signal':'CALL','as_of':decision.isoformat(),'target_timestamp':(decision+pd.Timedelta(minutes=horizon)).isoformat(),'price':1.,'outcome':'pending'}
    result=score([r],raw)[0]
    assert result['future_price']==raw.iloc[60+horizon-1].close and result['outcome']=='correct'
    target_index=60+horizon-1;missing=score([r],raw.drop(index=target_index))[0];assert missing['outcome']=='unavailable'
    r['price']=raw.iloc[target_index].close;equal=score([r],raw)[0];assert equal['outcome']=='incorrect' and equal['unchanged']


def test_future_mutation_cannot_change_past_signals_and_prefix_matches():
    raw=candles(3);c=Rules(ema_fast=3,ema_slow=5,adx_period=3)
    cutoff=raw.iloc[950].timestamp+pd.Timedelta(minutes=1)
    a,_=generate(raw,c,observed_at=cutoff)
    changed=raw.copy();changed.loc[changed.timestamp>=cutoff,['open','high','low','close']]*=2
    b,_=generate(changed,c,observed_at=cutoff)
    prefix,_=generate(raw.loc[raw.timestamp<cutoff],c,observed_at=cutoff)
    assert a==b==prefix
    full,_=generate(changed,c)
    assert [r for r in full if pd.Timestamp(r['as_of'])<=cutoff]==a


def test_precision_denominator_and_intervals():
    r=lambda signal,outcome:{'signal':signal,'outcome':outcome,'as_of':'2025-01-02T05:00:00Z','movement':1.,'complete':True}
    m=summary([r('CALL','correct'),r('PUT','incorrect'),r('CALL','unavailable'),r('NO TRADE','not_applicable')])
    assert m['directional_precision']==.5 and m['coverage']==.75 and m['unavailable_count']==1
    assert m['wilson95'][0]<.5<m['wilson95'][1]
    assert summary([r('NO TRADE','not_applicable')])['directional_precision'] is None


def test_live_bounded_warmup_equals_full_history_exactly():
    from app.engine import warmup_sessions
    raw=candles(12);c=Rules(ema_fast=3,ema_slow=5,adx_period=3)
    full,_=generate(raw,c)
    day=raw.iloc[-1].timestamp.tz_convert('Asia/Kolkata').normalize()
    count=warmup_sessions(c)
    days=sorted(raw.timestamp.dt.tz_convert('Asia/Kolkata').dt.strftime('%Y-%m-%d').unique())
    bounded=raw.loc[raw.timestamp>=pd.Timestamp(days[-count-1],tz='Asia/Kolkata')]
    recent,_=generate(bounded,c,start=day)
    expected=[r for r in full if pd.Timestamp(r['as_of'])>=day]
    assert recent==expected

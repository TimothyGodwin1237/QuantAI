import json

import numpy as np
import pandas as pd
import pytest

from app.engine import RuleState,aggregate,atr,adx,decide,generate,prepare,score
from app.schemas import Rules,ConfigWrite,ConfigView
from app.services import Live
from conftest import candles
from test_live import ReplayMarket


def row(**values):
    return {'as_of':pd.Timestamp('2025-01-02 10:00',tz='Asia/Kolkata'),'complete':True,'open':109.,'low':108.,'high':111.,'close':110.,
            'ema_fast':109.,'ema_slow':108.,'adx':30.,'atr':2.,'previous_high':109.5,'previous_low':107.,
            'higher_complete':True,'higher_close':112.,'higher_ema_fast':111.,'higher_ema_slow':108.,**values}


def test_v2_call_put_filters_and_reasons():
    c=Rules(strategy_version='v2');assert c.candle_timeframe=='1m'
    r=row();assert decide(r,c,RuleState())[0]=='CALL'
    assert 'PULLBACK_RECOVERY' in r['accepted_conditions']
    bearish=row(open=111.,high=112.,low=109.,close=110.,ema_fast=111.,ema_slow=112.,higher_close=108.,higher_ema_fast=109.,higher_ema_slow=112.)
    assert decide(bearish,c,RuleState())[0]=='PUT'
    for values,reason in [({'higher_close':100.},'COMPLETED_HIGHER_TREND'),({'low':109.5},'PULLBACK_RECOVERY'),({'atr':.5},'ATR_EXTENSION'),({'atr':0},'ATR_EXTENSION'),({'adx':25},'ADX_STRENGTH'),({'complete':False},'COMPLETE_ENTRY_CANDLE')]:
        assert reason in decide(row(**values),c,RuleState())[1]
    for key in ['enable_higher_tf_filter','enable_pullback_entry','enable_atr_extension_filter','enable_trend_filter','enable_adx_filter']:
        with pytest.raises(ValueError):Rules(**{key:False})
    assert decide(row(as_of=pd.Timestamp('2025-01-02 15:27',tz='Asia/Kolkata')),c,RuleState())[0]=='NO TRADE'
    state=RuleState();assert decide(row(),c,state)[0]=='CALL'
    assert 'OVERLAPPING_PREDICTION' in decide(row(as_of=pd.Timestamp('2025-01-02 10:01',tz='Asia/Kolkata')),c,state)[1]


def test_first_dataset_prefix_with_no_completed_higher_bar_is_no_trade():
    rows,_=generate(candles(1).iloc[:3],Rules(strategy_version='v2'))
    assert len(rows)==3 and all(r['signal']=='NO TRADE' for r in rows)
    assert all(r['higher_as_of'] is None for r in rows)


@pytest.mark.parametrize('entry,higher',[('1m','5m'),('3m','10m'),('5m','15m'),('10m','30m'),('15m','3m'),('30m','1m')])
def test_dynamic_completed_higher_no_future_mutation(entry,higher):
    raw=candles(3);c=Rules(strategy_version='v2',entry_timeframe=entry,higher_tf_timeframe=higher,ema_fast=2,ema_slow=3,adx_period=2,atr_period=2)
    features,_=prepare(raw,c)
    matched=features.dropna(subset=['higher_as_of'])
    assert (matched.higher_as_of<=matched.as_of).all()
    assert (matched.higher_as_of.dt.tz_convert('Asia/Kolkata').dt.date==matched.as_of.dt.tz_convert('Asia/Kolkata').dt.date).all()
    cutoff=raw.iloc[600].timestamp+pd.Timedelta(minutes=1)
    original=generate(raw,c,observed_at=cutoff)[0]
    altered=raw.copy();altered.loc[altered.timestamp>=cutoff,['open','high','low','close']]*=3
    assert original==generate(altered,c,observed_at=cutoff)[0]
    assert original==[r for r in generate(altered,c)[0] if pd.Timestamp(r['as_of'])<=cutoff]


def test_incomplete_latest_higher_bar_is_not_replaced_by_older_bar():
    raw=candles(2).drop(index=377)
    c=Rules(strategy_version='v2',ema_fast=2,ema_slow=3,adx_period=2,atr_period=2)
    features,_=prepare(raw,c)
    at=pd.Timestamp('2025-01-03 09:20',tz='Asia/Kolkata')
    r=features.loc[features.as_of==at].iloc[0]
    assert not r.higher_complete and pd.isna(r.higher_close)
    assert r.higher_as_of==at


def test_trusted_talib_reference_and_documented_seed_convergence():
    talib=pytest.importorskip('talib')
    rng=np.random.default_rng(42);close=24000+rng.normal(0,1,2000).cumsum();high=close+rng.uniform(.1,2,2000);low=close-rng.uniform(.1,2,2000)
    np.testing.assert_allclose(atr(high,low,close,14),talib.ATR(high,low,close,14),equal_nan=True,atol=1e-12)
    # Legacy ADX uses a simple-average first DM seed; TA-Lib Wilder-smooths
    # the first DM update. The convention differs during warmup and converges.
    np.testing.assert_allclose(adx(high,low,close,14)[600:],talib.ADX(high,low,close,14)[600:],atol=1e-10)
    ema=pd.Series(close).ewm(span=9,adjust=False,min_periods=9).mean().to_numpy()
    np.testing.assert_allclose(ema[600:],talib.EMA(close,9)[600:],atol=1e-10)


def test_v2_snapshot_cache_and_live_prefix_parity(store):
    c=Rules(strategy_version='v2',ema_fast=3,ema_slow=5,adx_period=3,atr_period=3)
    saved=store.create_config(ConfigWrite(name='V2',parameters=c));store.activate(saved['id'])
    cached=store.fetch_cache();assert cached['configuration']['parameters']['strategy_version']=='v2'
    assert json.loads(store.cache_path.read_text())['configuration']['parameters']['entry_timeframe']=='1m'
    snapshot=ConfigView.model_validate(saved).model_dump(mode='json')
    raw=candles(2);market=ReplayMarket(raw);market.position=490;day=raw.iloc[490].timestamp.tz_convert('Asia/Kolkata').normalize()
    store.save_live({'last_minute':raw.iloc[490].timestamp.isoformat(),'current_config':snapshot,'config_applied_at':day.isoformat(),'active_until':None})
    clock=lambda:raw.iloc[market.position].timestamp+pd.Timedelta(minutes=1,seconds=1)
    live=Live(store,market,clock)
    for index in range(491,521):market.position=index;live.tick()
    expected,_=generate(raw.iloc[:521],c,start=raw.iloc[490].timestamp+pd.Timedelta(minutes=1,microseconds=1),observed_at=clock())
    actual=store.rows('live')['rows']
    for a,b in zip(actual,expected):
        for key in ['as_of','signal','price','ema_fast','ema_slow','adx','atr','higher_as_of','higher_ema_fast','reasons']:assert a[key]==b[key],key
    assert len(actual)==len(expected)
    before=len(actual);live.tick();assert store.rows('live')['total']==before

import pandas as pd
import pytest

from app.engine import STRATEGY_VERSION,generate
from app.schemas import ConfigView,ConfigWrite,Rules
from app.services import Live
from conftest import candles


class ReplayMarket:
    def __init__(self,data):self.data=data;self.position=490
    def latest(self):return self.data.iloc[self.position].timestamp.to_pydatetime()
    def load(self,start,end,config=None):
        part=self.data.iloc[:self.position+1]
        if config is None:return part.loc[(part.timestamp>=start)&(part.timestamp<end)].copy()
        return part.copy()


def test_actual_live_batch_parity_restart_and_activation_boundary(store):
    config=Rules(ema_fast=3,ema_slow=5,adx_period=3)
    original=store.get_config(active=True)
    saved=store.update_config(original['id'],ConfigWrite(name='Live',parameters=config,expected_version=1))
    store.activate(original['id'])
    snapshot=ConfigView.model_validate(saved).model_dump(mode='json')
    raw=candles(2);market=ReplayMarket(raw)
    day=raw.iloc[490].timestamp.tz_convert('Asia/Kolkata').normalize()
    store.save_live({'last_minute':raw.iloc[490].timestamp.isoformat(),'current_config':snapshot,'config_applied_at':day.isoformat(),'active_until':None})
    clock=lambda:raw.iloc[market.position].timestamp+pd.Timedelta(minutes=1,seconds=1)
    service=Live(store,market,clock)
    for index in range(491,521):market.position=index;service.tick()
    expected,_=generate(raw.iloc[:521],config,start=raw.iloc[490].timestamp+pd.Timedelta(minutes=1,microseconds=1),observed_at=clock())
    actual=store.rows('live')['rows']
    assert len(actual)==len(expected)
    assert [(x['as_of'],x['signal'],x['ema_fast'],x['adx']) for x in actual]==[(x['as_of'],x['signal'],x['ema_fast'],x['adx']) for x in expected]
    before=store.rows('live')['total'];Live(store,market,clock).tick();assert store.rows('live')['total']==before
    other=store.create_config(ConfigWrite(name='New3m',parameters=Rules(entry_timeframe='3m',ema_fast=3,ema_slow=5,adx_period=3)))
    store.activate(other['id'])
    for index in range(521,525):
        market.position=index;service.tick()
        state=store.load_live();minute=(index-375)+1
        if minute%3==0:
            assert state['current_config']['id']==other['id'];break


def test_live_pending_resolves_exact_price_and_stale_source_disclosed(store):
    raw=candles(2);market=ReplayMarket(raw);market.position=510
    config=ConfigView.model_validate(store.get_config(active=True)).model_dump(mode='json')
    start=raw.iloc[500].timestamp
    row={'as_of':start.isoformat(),'target_timestamp':(start+pd.Timedelta(minutes=5)).isoformat(),'signal':'CALL','price':1.,'outcome':'pending'}
    store.save_predictions('live',config,STRATEGY_VERSION,[row])
    service=Live(store,market,lambda:raw.iloc[510].timestamp+pd.Timedelta(minutes=1))
    service.resolve_pending(service.clock());result=store.rows('live')['rows'][0]
    assert result['outcome']=='correct' and result['future_price']==raw.iloc[504].close
    service.clock=lambda:pd.Timestamp('2026-11-15',tz='UTC');service.tick()
    assert service.status['state']=='stale_database'

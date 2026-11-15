import json

import pytest
from sqlalchemy import select,update

from app.schemas import Rules,ConfigWrite
from app.storage import Store,configs,revisions,now


def test_v2_a5_is_the_only_supported_strategy():
    c=Rules()
    assert c.strategy_version=='v2' and c.candle_timeframe==c.entry_timeframe=='1m'
    assert c.higher_tf_timeframe=='5m' and c.max_ema_distance_atr==.75
    with pytest.raises(ValueError):Rules(strategy_version='v1')
    with pytest.raises(ValueError):Rules(breakout_mode='range_hold')
    for key in ['enable_trend_filter','enable_adx_filter','enable_pullback_entry','enable_higher_tf_filter','enable_atr_extension_filter']:
        with pytest.raises(ValueError):Rules(**{key:False})


def test_additive_legacy_transition_is_idempotent_and_preserves_history(store):
    with store.engine.begin() as c:
        c.execute(update(configs).values(active=False))
        legacy={'id':'legacy','name':'Old V1','version':1,'active':True,'active_version':1,
                'parameters':{'strategy_version':'v1','candle_timeframe':'5m','enable_breakout_filter':True},'created_at':now(),'updated_at':now()}
        c.execute(configs.insert().values(**legacy));store._revision(c,legacy)
        v2={**legacy,'id':'old-v2','name':'Old A5','active':False,'active_version':None,
            'parameters':{**Rules().model_dump(),'breakout_mode':'previous_candle','enable_breakout_filter':True}}
        c.execute(configs.insert().values(**v2));store._revision(c,v2)
        before=[dict(r) for r in c.execute(select(revisions)).mappings()]
    store.cache_path.write_text(json.dumps({'configuration':{'parameters':legacy['parameters']}}))
    store.ensure_default()
    active=store.get_config(active=True)
    assert active['parameters']==Rules().model_dump() and active['name']=='NIFTY V2 / A5'
    assert all(x['parameters']['strategy_version']=='v2' for x in store.list_configs())
    assert store.get_config('old-v2')['version']==2
    with pytest.raises(ValueError,match='retired'):store.get_config('legacy')
    with pytest.raises(ValueError,match='retired'):store.activate('legacy')
    with store.engine.connect() as c:
        after=[dict(r) for r in c.execute(select(revisions)).mappings()]
    assert all(r in after for r in before)
    store.ensure_default()
    with store.engine.connect() as c:assert len(c.execute(select(revisions)).all())==len(after)
    assert store.get_config(active=True)['id']==active['id']
    assert store.cache_status()['cached'] is None
    assert store.fetch_cache()['configuration']['parameters']['strategy_version']=='v2'


def test_removed_routes_and_legacy_config_cannot_run(store,tmp_path):
    from fastapi.testclient import TestClient
    from app.main import create_app
    from test_storage_api import FakeMarket
    app=create_app(store.engine,FakeMarket(),initialize=False,live_enabled=False,cache_path=tmp_path/'cache.json')
    with TestClient(app) as client:
        assert client.get('/api/backtest/ablation').status_code==404
        assert client.get('/api/research/comparison').status_code==404
        assert client.post('/api/configs',json={'name':'Legacy','parameters':{'strategy_version':'v1'}}).status_code==422
        active=client.get('/api/configs/active').json()
        assert active['parameters']['strategy_version']=='v2'
        assert not any('breakout' in k for k in active['parameters'])

import json
import time
from datetime import date

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select

from app.main import create_app
from app.schemas import ConfigWrite,Rules,RunRequest
from app.storage import revisions
from conftest import candles


def test_versions_activation_cache_and_snapshot(store):
    original=store.get_config(active=True)
    other=store.create_config(ConfigWrite(name='Other',parameters=Rules(entry_timeframe='3m')))
    assert not other['active'];store.fetch_cache();cached=json.loads(store.cache_path.read_text())
    request=RunRequest(config_id=original['id'],from_date=date(2025,1,2),to_date=date(2025,1,3),request_key='test-request')
    run,new=store.start_run(request,'test');assert new
    edited=store.update_config(original['id'],ConfigWrite(name='Changed',parameters=Rules(ema_fast=8),expected_version=1))
    assert edited['version']==2 and store.get_run(run['id'])['snapshot']['parameters']['ema_fast']==9
    # Saving a new revision does not implicitly activate it.
    assert store.get_config(active=True)['version']==1 and store.cache_status()['synchronized']
    assert json.loads(store.cache_path.read_text())==cached
    store.activate(original['id'])
    assert store.get_config(active=True)['version']==2 and not store.cache_status()['synchronized']
    with pytest.raises(ValueError,match='changed'):store.update_config(original['id'],ConfigWrite(name='Old',parameters=Rules(),expected_version=1))
    store.activate(other['id']);assert sum(x['active'] for x in store.list_configs())==1
    fetched=store.fetch_cache();assert fetched['configuration']['id']==other['id'] and store.cache_status()['synchronized']
    assert store.start_run(request,'test')[1] is False
    with store.engine.connect() as c:assert len(c.execute(select(revisions)).all())==3


def test_atomic_cache_failure_preserves_runtime(store,monkeypatch):
    import app.storage as module
    before=store.fetch_cache();raw=store.cache_path.read_bytes()
    monkeypatch.setattr(module,'atomic_json',lambda *args:(_ for _ in ()).throw(OSError('disk full')))
    with pytest.raises(OSError):store.fetch_cache()
    assert store.runtime==before and store.cache_path.read_bytes()==raw


class FakeMarket:
    def __init__(self):self.data=candles(4)
    def coverage(self):return {'rows':len(self.data)}
    def load(self,*args,**kwargs):return self.data.copy()


def test_fastapi_configuration_backtest_and_websocket(store,tmp_path):
    app=create_app(store.engine,FakeMarket(),initialize=False,live_enabled=False,cache_path=tmp_path/'api-cache.json')
    with TestClient(app) as client:
        assert client.get('/api/health').status_code==200
        active=client.get('/api/configs/active').json();ident=active['id']
        assert client.post('/api/config/fetch').json()['configuration']['id']==ident
        assert client.get('/api/config/cache').json()['synchronized']
        invalid=client.post('/api/configs',json={'name':'bad','parameters':{'ema_fast':50,'ema_slow':21}});assert invalid.status_code==422
        created=client.post('/api/configs',json={'name':'Test','parameters':Rules(ema_fast=3,ema_slow=5,adx_period=3).model_dump()}).json()
        assert not created['active'];assert client.post('/api/configs/'+created['id']+'/activate').status_code==200
        payload={'config_id':created['id'],'from_date':'2025-01-02','to_date':'2025-01-07','request_key':'api-test-unique'}
        response=client.post('/api/backtests',json=payload);assert response.status_code==202
        run=response.json()
        for _ in range(100):
            detail=client.get('/api/backtests/'+run['id']).json()
            if detail['status'] in ['completed','failed']:break
            time.sleep(.03)
        assert detail['status']=='completed',detail
        assert detail['metrics']['prediction_count']>0
        assert client.post('/api/backtests',json=payload).json()['id']==run['id']
        assert client.get('/api/backtests/'+run['id']+'/signals').json()['total']==detail['metrics']['prediction_count']
        assert client.get('/api/backtests/compare?ids='+run['id']).status_code==200
        with client.websocket_connect('/ws/replay') as ws:
            assert ws.receive_json()['type']=='status'
            ws.send_json([]);assert ws.receive_json()['type']=='error'
            ws.send_text('invalid json');assert ws.receive_json()['type']=='error'
            ws.send_json({'action':'speed','speed':'wrong'});assert ws.receive_json()['type']=='error'
            ws.send_json({'action':'play','run_id':run['id'],'speed':'max'})
            frames=[]
            for _ in range(50):
                message=ws.receive_json()
                if message['type']=='frames':frames.extend(message['frames'])
                if message['type']=='complete':break
            assert len(frames)==1500
            for frame in frames:
                if frame['decision'] and frame['decision']['signal']!='NO TRADE':
                    assert frame['decision']['future_price'] is None and frame['decision']['outcome']=='pending'
            ws.send_json({'action':'reset'});assert ws.receive_json()['type']=='reset'


def test_duplicate_prediction_prevention(store):
    c=store.get_config(active=True);from app.schemas import ConfigView
    c=ConfigView.model_validate(c).model_dump(mode='json')
    row={'as_of':'2025-01-02T05:00:00Z','target_timestamp':'2025-01-02T05:05:00Z','signal':'CALL','outcome':'pending'}
    store.save_predictions('live',c,'test',[row]);store.save_predictions('live',c,'test',[row])
    assert store.rows('live')['total']==1

from datetime import date

import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.main import create_app
from app.premium import Risk,charges,exit_trade,replay_signals,simulate
from app.schemas import RunRequest
from app.storage import Store
from conftest import candles


def bars(first='2026-07-02T04:00:00Z'):
    return [{'timestamp':pd.Timestamp(first).isoformat(),'open':100.,'high':112.,'low':94.,'close':103.,'volume':100.}]


def test_ambiguous_fills_percentage_risk_and_missing_bars():
    data=bars();at=data[0]['timestamp']
    stop=exit_trade(data,at);target=exit_trade(data,at,'target_first')
    assert stop['exit']==95 and target['exit']==110 and stop['ambiguous']
    assert exit_trade(data,at,settings={'mode':'percent','target':10,'stop':5})==stop
    assert exit_trade([],at)['missing_entry']
    delayed=bars('2026-07-02T04:01:00Z');assert exit_trade(delayed,at)['missing_entry']
    missing=bars();missing[0].update(high=104.,low=96.);missing+=bars('2026-07-02T04:02:00Z')
    assert exit_trade(missing,at)['reason']=='MISSING_DUPLICATE_OR_INVALID_CONTRACT_BAR'
    assert exit_trade(data+data,at)['unresolved']
    with pytest.raises(ValueError):Risk(mode='percent',stop=100)
    with pytest.raises(ValueError):Risk(target=float('nan'))


def test_fee_components_two_scenarios_ledger_and_session_anchor():
    records=[{'as_of':'2026-07-02T04:00:00Z','price':24001.,'signal':'CALL'},
             {'as_of':'2026-07-02T04:00:00Z','price':24001.,'signal':'NO TRADE'}]
    signals=replay_signals(records)
    assert len(signals)==1 and pd.Timestamp(signals[0]['timestamp'])==pd.Timestamp('2026-07-02T03:59Z')
    result=simulate(signals,{'from_date':'2026-07-02','to_date':'2026-07-02'},lambda s:dict(rows=bars(),strike=24000,expiry='2026-07-07'))
    assert result['lot_size']==65
    conservative,optimistic=result['scenarios']
    assert conservative['trades'][0]['gross']==-325 and optimistic['trades'][0]['gross']==650
    for s in result['scenarios']:
        trade=s['trades'][0]
        assert trade['net']==pytest.approx(trade['gross']-trade['fees'])
        assert s['ending_balance']==pytest.approx(50000+trade['net'])
        assert s['monthly'][0]['closing']==s['ending_balance']
    buy=charges(100,'buy','2026-07-02');sell=charges(110,'sell','2026-07-02')
    assert buy['brokerage']==20 and buy['stt']==0 and buy['stamp']==pytest.approx(.195)
    assert sell['stamp']==0 and sell['stt']==pytest.approx(10.725)
    assert buy['total']==pytest.approx(sum(v for k,v in buy.items() if k!='total'))
    with pytest.raises(ValueError,match='2026 only'):simulate([],{'from_date':'2025-01-01','to_date':'2025-01-02'},lambda s:None)


def test_overlap_and_unresolved_account_do_not_invent_balance():
    signals=[{'timestamp':'2026-07-02T03:59:00Z','as_of':'2026-07-02T04:00:00Z','close':24000,'ai_signal':'CALL'},
             {'timestamp':'2026-07-02T04:00:00Z','as_of':'2026-07-02T04:01:00Z','close':24000,'ai_signal':'PUT'}]
    unresolved=simulate(signals,{'from_date':'2026-07-02','to_date':'2026-07-03'},lambda s:dict(rows=[{**bars()[0],'high':104.,'low':96.}],strike=24000,expiry='2026-07-07'))
    assert unresolved['scenarios'][0]['ending_balance'] is None
    assert unresolved['scenarios'][0]['monthly'][0]['closing'] is None
    data=[{**bars()[0],'high':104.,'low':96.},*bars('2026-07-02T04:01:00Z')]
    result=simulate(signals,{'from_date':'2026-07-02','to_date':'2026-07-02'},lambda s:dict(rows=data,strike=24000,expiry='2026-07-07'))
    assert result['scenarios'][0]['skipped'][0]['reason']=='POSITION_OPEN'


def test_results_use_no_database_writes_and_clear_on_new_store(store):
    statements=[]
    def inspect(conn,cursor,statement,parameters,context,many):statements.append(statement.strip().lower())
    event.listen(store.engine,'before_cursor_execute',inspect)
    config=store.get_config(active=True)
    req=RunRequest(config_id=config['id'],from_date=date(2026,7,2),to_date=date(2026,7,2),request_key='memory-test')
    run,_=store.start_run(req,'test');store.save_predictions(run['id'],config,'test',[{'as_of':'2026-07-02T04:00Z','target_timestamp':'2026-07-02T04:05Z','signal':'CALL','outcome':'pending'}])
    store.set_run(run['id'],status='completed',metrics={'test':True});store.save_live({'cursor':'test'})
    assert store.get_run(run['id'])['metrics']=={'test':True} and store.rows(run['id'])['total']==1
    assert not any(s.startswith(('insert','update','delete','create','alter')) for s in statements)
    restarted=Store(store.engine,store.cache_path)
    assert restarted.history()==[] and restarted.load_live() is None and restarted.rows(run['id'])['total']==0
    assert restarted.get_config(active=True)['id']==config['id']
    store.clear_run(run['id']);assert store.history()==[]
    event.remove(store.engine,'before_cursor_execute',inspect)


def test_ws_calculate_and_trade_endpoint_uses_frozen_server_signal(store,tmp_path):
    class Market:
        def load(self,*args):
            frame=candles(1).iloc[:20].copy();frame.timestamp=frame.timestamp+pd.Timedelta(days=546)
            return frame
    class Options:
        def contract(self,s):return dict(rows=bars(s['as_of']),strike=24000,expiry='2026-07-07')
        def selected_contract(self,s,side,strike,expiry):
            assert s['ai_signal']==side=='PUT'
            return dict(rows=bars(s['as_of']),strike=strike,expiry=expiry)
    with TestClient(create_app(store.engine,Market(),initialize=False,live_enabled=False,options=Options(),cache_path=tmp_path/'cache.json')) as client:
        active=client.get('/api/configs/active').json();actual=client.app.state.store
        run,_=actual.start_run(RunRequest(config_id=active['id'],from_date=date(2026,7,2),to_date=date(2026,7,2),request_key='ws-premium'), 'test')
        row={'as_of':'2026-07-02T04:00:00Z','target_timestamp':'2026-07-02T04:05:00Z','price':24000,'signal':'CALL','outcome':'correct'}
        actual.save_predictions(run['id'],active,'test',[row]);actual.set_run(run['id'],status='completed',metrics={})
        payload={'run_id':run['id'],'as_of':row['as_of'],'settings':{'target':10,'stop':5}}
        assert client.post('/api/premium-trade',json=payload).status_code==409
        with client.websocket_connect('/ws/replay') as ws:
            ws.receive_json();ws.send_json({'action':'premium_simulation'});assert ws.receive_json()['type']=='premium_error'
            ws.send_json({'action':'play','run_id':run['id'],'speed':'max'})
            while ws.receive_json()['type']!='complete':pass
            ws.send_json({'action':'premium_simulation','settings':{'target':10,'stop':5}})
            while True:
                message=ws.receive_json()
                assert message['type'] not in ('error','premium_error'),message
                if message['type']=='premium_result':break
            assert message['result']['scenarios'][0]['trades'][0]['gross']==-325
            single=client.post('/api/premium-trade',json=payload)
            assert single.status_code==200 and single.json()['scope']=='isolated_trade'
            selected=client.post('/api/premium-trade',json={**payload,'option_type':'PUT','strike':23950,'expiry_date':'2026-07-07'})
            assert selected.status_code==200
            chosen=selected.json()['scenarios'][0]['trades'][0]
            assert (chosen['side'],chosen['strike'],chosen['expiry'])==('PUT',23950,'2026-07-07')
            assert actual.rows(run['id'])['rows'][0]['signal']=='CALL'
            assert client.post('/api/premium-trade',json={**payload,'as_of':'2026-07-02T07:00Z'}).status_code==409
            ws.send_json({'action':'reset'});assert ws.receive_json()['type']=='reset'
            assert client.post('/api/premium-trade',json=payload).status_code==409


def test_selected_chart_contract_preserves_exact_side_strike_and_expiry():
    from app.options import Options
    from app.premium import TradeRequest
    options=Options(None);seen=[]
    def quotes(at,side,strike,through):
        seen.append((side,strike))
        return {'expiry_date':'2026-07-07','candles':bars()}
    options.candles=quotes
    signal={'timestamp':'2026-07-02T03:59:00Z','as_of':'2026-07-02T04:00:00Z','close':24000,'ai_signal':'CALL'}
    selected=options.selected_contract(signal,'PUT',23950,'2026-07-07')
    assert seen==[('PUT',23950)] and selected['strike']==23950
    assert pd.Timestamp(selected['rows'][0]['timestamp'])==pd.Timestamp(signal['as_of'])
    assert signal['ai_signal']=='CALL'
    with pytest.raises(ValueError,match='unavailable'):options.selected_contract(signal,'PUT',23950,'2026-07-14')
    with pytest.raises(ValueError):TradeRequest(run_id='test',as_of=signal['as_of'],strike=23950)

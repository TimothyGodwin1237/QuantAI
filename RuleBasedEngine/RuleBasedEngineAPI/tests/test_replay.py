import asyncio

import pandas as pd

from app.replay import Replay
from conftest import candles


def test_missing_target_marker_is_streamed_without_inventing_market_price():
    data=candles(1).iloc[:20].drop(index=14)
    base=data.iloc[0].timestamp
    r={'as_of':(base+pd.Timedelta(minutes=10)).isoformat(),'target_timestamp':(base+pd.Timedelta(minutes=15)).isoformat(),
        'signal':'CALL','outcome':'unavailable','future_price':None,'movement':None}
    class Store:
        def set_run(self,*args,**kwargs):pass
        def get_run(self,ident):return {'status':'completed','from_date':'2025-01-02','to_date':'2025-01-02','snapshot':{},'metrics':{}}
        def rows(self,*args):return {'rows':[r]}
    class Market:
        def load(self,*args):return data
    class Socket:
        def __init__(self):self.sent=[]
        async def send_json(self,message):self.sent.append(message)
    async def scenario():
        ws=Socket();session=Replay(ws,Store(),Market());session.speed='max'
        await session.play('run',0)
        frames=[f for m in ws.sent if m['type']=='frames' for f in m['frames']]
        marker=[f for f in frames if f['as_of']==r['target_timestamp']][0]
        assert marker['candle'] is None and marker['outcomes']==[r]
        signal=[f for f in frames if f['decision']][0]['decision']
        assert signal['outcome']=='pending' and signal['future_price'] is None
        assert ws.sent[-1]['type']=='complete'
    asyncio.run(scenario())


def test_pause_prevents_delivery_until_resumed():
    data=candles(1).iloc[:3]
    class Store:
        def set_run(self,*args,**kwargs):pass
        def get_run(self,ident):return {'status':'completed','from_date':'2025-01-02','to_date':'2025-01-02','snapshot':{},'metrics':{}}
        def rows(self,*args):return {'rows':[]}
    class Market:
        def load(self,*args):return data
    class Socket:
        def __init__(self):self.sent=[]
        async def send_json(self,message):self.sent.append(message)
    async def scenario():
        ws=Socket();session=Replay(ws,Store(),Market());session.speed='max';session.paused=True
        task=asyncio.create_task(session.play('run',0));await asyncio.sleep(.1)
        assert not any(m['type']=='frames' for m in ws.sent)
        session.paused=False;await asyncio.wait_for(task,1)
        assert sum(len(m['frames']) for m in ws.sent if m['type']=='frames')==3
    asyncio.run(scenario())


def test_current_day_replay_never_streams_after_saved_observation_cutoff():
    data=candles(1).iloc[:20];cutoff=data.iloc[9].timestamp+pd.Timedelta(minutes=1)
    class Store:
        def set_run(self,*args,**kwargs):pass
        def get_run(self,ident):return {'status':'completed','from_date':'2025-01-02','to_date':'2025-01-02','snapshot':{},'metrics':{'observation_cutoff':cutoff.isoformat()}}
        def rows(self,*args):return {'rows':[]}
    class Market:
        def load(self,*args):return data
    class Socket:
        def __init__(self):self.sent=[]
        async def send_json(self,message):self.sent.append(message)
    async def scenario():
        ws=Socket();session=Replay(ws,Store(),Market());session.speed='max';await session.play('run',0)
        frames=[f for m in ws.sent if m['type']=='frames' for f in m['frames']]
        assert len(frames)==10 and max(pd.Timestamp(f['as_of']) for f in frames)==cutoff
    asyncio.run(scenario())

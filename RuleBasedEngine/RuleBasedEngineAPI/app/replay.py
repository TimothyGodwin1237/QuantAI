"""Per-connection memory playback and retrospective premium calculation."""
import asyncio
from threading import Event

import pandas as pd
from fastapi import WebSocketDisconnect

from .market import bounds
from .engine import clean_minutes
from .premium import Risk,replay_signals,simulate

SPEEDS=[1,5,10,50,'max']


class Replay:
    def __init__(self,ws,store,market,options=None):
        self.ws=ws;self.store=store;self.market=market;self.speed=50;self.paused=False;self.stop=False;self.epoch=0;self.task=None;self.send_lock=asyncio.Lock()
        self.options=options;self.finished_run=None;self.premium_task=None;self.cancel_premium=Event()

    async def send(self,kind,**data):
        async with self.send_lock:await self.ws.send_json({'type':kind,**data})

    async def play(self,ident,epoch):
        try:
            while epoch==self.epoch:
                run=await asyncio.to_thread(self.store.get_run,ident)
                if run['status']=='completed':break
                await self.send('progress',run_id=ident,state=run['status'],progress=run['progress'])
                if run['status'] in ['failed','interrupted']:raise ValueError(run['error'] or 'Backtest interrupted')
                await asyncio.sleep(.3)
            if epoch!=self.epoch:return
            start,end=bounds(run['from_date'],run['to_date'])
            raw=await asyncio.to_thread(self.market.load,start,end)
            raw,_=clean_minutes(raw)
            records=(await asyncio.to_thread(self.store.rows,ident,0,2000000))['rows']
            cutoff=pd.Timestamp((run.get('metrics') or {}).get('observation_cutoff') or run.get('completed_at') or pd.Timestamp.now(tz='UTC'))
            if cutoff.tzinfo is None:cutoff=cutoff.tz_localize('UTC')
            cutoff=min(cutoff,end)
            raw=raw.loc[raw.timestamp+pd.Timedelta(minutes=1)<=cutoff]
            decisions={pd.Timestamp(r['as_of']):r for r in records};resolutions={}
            for r in records:
                if r['signal']!='NO TRADE' and pd.Timestamp(r['target_timestamp'])<=cutoff:resolutions.setdefault(pd.Timestamp(r['target_timestamp']),[]).append(r)
            candles={r['timestamp']+pd.Timedelta(minutes=1):r for r in raw.to_dict('records')}
            # Missing closing minutes still need explicit decision/outcome markers.
            events=sorted(set(candles)|set(decisions)|set(resolutions))
            await self.send('ready',run_id=ident,total=len(events),source_candles=len(candles),snapshot=run['snapshot'],clock='1x=60 seconds per market frame; closures skipped; missing-price frames carry null candle')
            batch=[];position=0
            for close_at in events:
                while self.paused and epoch==self.epoch:await asyncio.sleep(.05)
                if epoch!=self.epoch:return
                r=decisions.get(close_at);decision=None
                if r:
                    decision={**r,'outcome':'pending' if r['signal']!='NO TRADE' else 'not_applicable','future_price':None,'movement':None}
                    decision.pop('opposite_direction',None);decision.pop('unchanged',None)
                row=candles.get(close_at);candle=None
                if row:
                    candle={k:(float(row[k]) if pd.notna(row[k]) else None) for k in ['open','high','low','close','volume']}
                    candle.update(timestamp=row['timestamp'].isoformat(),as_of=close_at.isoformat())
                batch.append({'as_of':close_at.isoformat(),'candle':candle,'decision':decision,'outcomes':resolutions.get(close_at,[])})
                position+=1
                if self.speed!='max' or len(batch)>=128:
                    await self.send('frames',frames=batch,processed=position,total=len(events));batch=[]
                    # Poll commands responsively; a speed change wakes the pacing loop.
                    if self.speed!='max':
                        deadline=asyncio.get_running_loop().time()+60/self.speed;prior=self.speed
                        while epoch==self.epoch and not self.paused and self.speed==prior and asyncio.get_running_loop().time()<deadline:
                            await asyncio.sleep(min(.05,max(0,deadline-asyncio.get_running_loop().time())))
                    else:await asyncio.sleep(0)
            if epoch==self.epoch:
                if batch:await self.send('frames',frames=batch,processed=position,total=len(events))
                self.finished_run=ident;self.store.set_run(ident,playback_complete=True)
                await self.send('complete',run_id=ident,metrics=run['metrics'])
        except asyncio.CancelledError:raise
        except Exception as exc:await self.send('error',message=str(exc) if isinstance(exc,(ValueError,LookupError)) else 'Replay failed; check backend logs.')

    async def calculate(self,settings,epoch):
        try:
            r=self.store.get_run(self.finished_run)
            signals=replay_signals(self.store.rows(r['id'],0,2000000)['rows'])
            progress={'processed':0,'total':len(signals)};cancel=self.cancel_premium
            worker=asyncio.create_task(asyncio.to_thread(simulate,signals,
                {'from_date':str(r['from_date']),'to_date':str(r['to_date'])},self.options.contract,
                settings.model_dump(),progress.update,cancel.is_set))
            try:
                while not worker.done():
                    if epoch!=self.epoch:cancel.set();return
                    await self.send('premium_progress',**progress)
                    await asyncio.wait([worker],timeout=.25)
                result=await worker
                if epoch==self.epoch:await self.send('premium_result',result=result)
            finally:
                if not worker.done():
                    cancel.set()
                    # Retrieve eventual thread completion without leaking an exception.
                    worker.add_done_callback(lambda t:t.exception() if not t.cancelled() else None)
        except asyncio.CancelledError:raise
        except Exception as exc:
            if epoch==self.epoch:await self.send('premium_error',message=str(exc) if isinstance(exc,(ValueError,LookupError)) else 'Premium calculation failed; check backend logs.')

    def clear_calculation(self):
        self.cancel_premium.set()
        if self.premium_task:self.premium_task.cancel()
        if self.finished_run:
            try:self.store.set_run(self.finished_run,playback_complete=False)
            except KeyError:pass
        self.finished_run=None

    async def loop(self):
        await self.send('status',state='idle',speeds=SPEEDS)
        try:
            while True:
                message=None
                try:
                    message=await self.ws.receive_json()
                    if not isinstance(message,dict):raise ValueError('Provide a playback command object')
                    action=message.get('action')
                    if action=='play':
                        if message.get('speed',self.speed) not in SPEEDS:raise ValueError('Invalid playback speed')
                        self.speed=message.get('speed',self.speed)
                        if self.task and not self.task.done() and self.paused:
                            self.paused=False;await self.send('status',state='playing');continue
                        if self.task:self.task.cancel()
                        self.clear_calculation()
                        self.epoch+=1;self.paused=False
                        self.task=asyncio.create_task(self.play(message['run_id'],self.epoch))
                    elif action=='pause':self.paused=True;await self.send('status',state='paused')
                    elif action=='speed':
                        if message.get('speed') not in SPEEDS:raise ValueError('Invalid playback speed')
                        self.speed=message['speed'];await self.send('speed',speed=self.speed)
                    elif action in ['stop','reset']:
                        self.clear_calculation()
                        self.epoch+=1;self.paused=False
                        if self.task:self.task.cancel()
                        await self.send('reset')
                    elif action=='premium_simulation':
                        if not self.finished_run:raise ValueError('Complete replay before calculating premium results')
                        if self.options is None:raise ValueError('Option quote source is unavailable')
                        if self.premium_task and not self.premium_task.done():raise ValueError('A premium calculation is already running')
                        settings=Risk.model_validate(message.get('settings') or {})
                        self.cancel_premium=Event()
                        self.premium_task=asyncio.create_task(self.calculate(settings,self.epoch))
                    else:raise ValueError('Unknown playback command')
                except (ValueError,KeyError) as exc:await self.send('premium_error' if isinstance(message,dict) and message.get('action')=='premium_simulation' else 'error',message=str(exc))
        except WebSocketDisconnect:pass
        finally:
            self.clear_calculation()
            self.epoch+=1
            if self.task:
                self.task.cancel()
                try:await self.task
                except (asyncio.CancelledError,WebSocketDisconnect):pass

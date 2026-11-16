import asyncio
from contextlib import asynccontextmanager
import logging
import os

import pandas as pd
from fastapi import FastAPI, Query, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .db import make_engine,migrate
from .market import Market,bounds
from .replay import Replay
from .schemas import ConfigView,ConfigWrite,RowsView,RunRequest,RunView
from .services import Jobs,Live
from .storage import Store
from .options import Options
from .premium import TradeRequest,replay_signals,simulate
from .signal_api import SignalRequest, evaluate

log=logging.getLogger(__name__)


def create_app(engine=None,market=None,initialize=True,live_enabled=True,cache_path=None,options=None):
    @asynccontextmanager
    async def lifespan(app):
        actual_engine=engine or make_engine()
        if initialize:migrate(actual_engine)
        store=Store(actual_engine,cache_path);store.ensure_default()
        app.state.store=store;app.state.market=market or Market(actual_engine)
        app.state.options=options or Options(actual_engine)
        app.state.jobs=Jobs(store,app.state.market);app.state.jobs.recover()
        app.state.live=Live(store,app.state.market)
        task=asyncio.create_task(app.state.live.loop()) if live_enabled else None
        try:yield
        finally:
            app.state.live.running=False
            if task:
                task.cancel()
                try:await task
                except asyncio.CancelledError:pass
            await asyncio.to_thread(app.state.jobs.close)
            if engine is None:actual_engine.dispose()

    app=FastAPI(title='NIFTY Rule-Based Engine',version='2.0.0',lifespan=lifespan)
    origins=os.getenv('RULE_ENGINE_UI_ORIGINS','http://localhost:3005,http://127.0.0.1:3005').split(',')
    app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=['GET','POST','PUT','DELETE'],allow_headers=['Content-Type'])

    @app.exception_handler(LookupError)
    async def missing(request,exc):return JSONResponse(status_code=404,content={'error':{'code':'not_found','message':str(exc)}})

    @app.exception_handler(ValueError)
    async def invalid(request,exc):return JSONResponse(status_code=409,content={'error':{'code':'invalid_operation','message':str(exc)}})

    @app.exception_handler(RequestValidationError)
    async def validation(request,exc):return JSONResponse(status_code=422,content={'error':{'code':'validation','message':'; '.join(str(e['msg']) for e in exc.errors())}})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(request,exc):
        log.exception('Database operation failed')
        return JSONResponse(status_code=503,content={'error':{'code':'database','message':'Database operation failed; check backend logs.'}})

    @app.exception_handler(Exception)
    async def internal_error(request,exc):
        log.exception('Request failed')
        return JSONResponse(status_code=500,content={'error':{'code':'internal','message':'Operation failed; existing configuration remains unchanged. Check backend logs.'}})

    @app.get('/api/health')
    def health(request:Request):return {'status':'ok','result_storage':'process_memory','persistent_storage':'configuration_versions_only','database':request.app.state.market.coverage()}

    @app.get('/api/configs',response_model=list[ConfigView])
    def configs(request:Request):return request.app.state.store.list_configs()

    @app.post('/api/signals/evaluate')
    def external_signal(data:SignalRequest,request:Request):
        return evaluate(data,request.app.state.store,request.app.state.market)

    @app.get('/api/signals/config')
    def signal_config(request:Request):
        from .engine import warmup_sessions
        from .schemas import Rules
        saved=request.app.state.store.get_config(active=True)
        return {**saved,'warmup_sessions':warmup_sessions(Rules.model_validate(saved['parameters']))}

    @app.get('/api/configs/active',response_model=ConfigView)
    def active(request:Request):return request.app.state.store.get_config(active=True)

    @app.post('/api/configs',response_model=ConfigView,status_code=201)
    def create(data:ConfigWrite,request:Request):return request.app.state.store.create_config(data)

    @app.put('/api/configs/{ident}',response_model=ConfigView)
    def edit(ident:str,data:ConfigWrite,request:Request):return request.app.state.store.update_config(ident,data)

    @app.post('/api/configs/{ident}/activate',response_model=ConfigView)
    def activate(ident:str,request:Request):return request.app.state.store.activate(ident)

    @app.post('/api/config/fetch')
    def fetch(request:Request):return request.app.state.store.fetch_cache()

    @app.get('/api/config/cache')
    def cache(request:Request):return request.app.state.store.cache_status()

    @app.get('/api/candles',response_model=RowsView)
    def candles(request:Request,from_date:str,to_date:str,offset:int=Query(0,ge=0),limit:int=Query(1000,ge=1,le=5000)):
        start,end=bounds(from_date,to_date)
        if end<start or (end-start).days>370:raise ValueError('Candle endpoint supports at most370 days')
        raw=request.app.state.market.load(start,end)
        from .engine import clean_minutes
        raw,_=clean_minutes(raw)
        rows=raw.iloc[offset:offset+limit].copy();rows['timestamp']=rows.timestamp.map(lambda x:x.isoformat())
        return {'rows':rows.astype(object).where(pd.notna(rows),None).to_dict('records'),'total':len(raw)}

    @app.post('/api/backtests',response_model=RunView,status_code=202)
    def backtest(data:RunRequest,request:Request):return request.app.state.jobs.submit(data)

    @app.get('/api/backtests',response_model=list[RunView])
    def history(request:Request):return request.app.state.store.history()

    @app.get('/api/backtests/compare')
    def compare(request:Request,ids:str):
        selected=[request.app.state.store.get_run(x) for x in ids.split(',')[:50]]
        return {'runs':selected,'note':'Compare equal date ranges. User-selected historical results do not establish an untouched test.'}

    @app.get('/api/backtests/{ident}',response_model=RunView)
    def run(ident:str,request:Request):return request.app.state.store.get_run(ident)

    @app.delete('/api/backtests/{ident}')
    def clear_session(ident:str,request:Request):
        request.app.state.store.clear_run(ident);return {'cleared':True,'storage':'memory'}

    @app.get('/api/option-candles')
    def option_candles(request:Request,timestamp:str,option_type:str,strike:int=Query(gt=0),through:str|None=None,
                       context_sessions:int=Query(0,ge=0,le=2)):
        return request.app.state.options.candles(timestamp,option_type,strike,through,context_sessions)

    @app.post('/api/premium-trade')
    def premium_trade(data:TradeRequest,request:Request):
        store=request.app.state.store;run=store.get_run(data.run_id)
        if not run.get('playback_complete'):raise ValueError('Complete replay before calculating a trade outcome')
        row=next((s for s in store.rows(data.run_id,0,2000000)['rows'] if s['as_of']==data.as_of),None)
        if not row or row['signal'] not in ('CALL','PUT'):raise ValueError('Choose an emitted CALL or PUT from this replay')
        signal=replay_signals([row]);day=str(pd.Timestamp(row['as_of']).tz_convert('Asia/Kolkata').date())
        loader=request.app.state.options.contract
        selected=None
        if data.option_type is not None:
            signal[0]['ai_signal']=data.option_type
            selected={'option_type':data.option_type,'strike':data.strike,'expiry_date':data.expiry_date}
            loader=lambda s:request.app.state.options.selected_contract(s,data.option_type,data.strike,data.expiry_date)
        result=simulate(signal,{'from_date':day,'to_date':day},loader,data.settings.model_dump())
        if selected:
            result['assumptions'][1]=f"65 units/lot; chart-selected {data.strike} {data.option_type}, expiry {data.expiry_date}; next-minute open entry."
        return {**result,'scope':'isolated_trade','run_id':data.run_id,'selected_contract':selected}

    @app.get('/api/backtests/{ident}/signals',response_model=RowsView)
    def signals(ident:str,request:Request,offset:int=Query(0,ge=0),limit:int=Query(500,ge=1,le=5000)):
        request.app.state.store.get_run(ident)
        return request.app.state.store.rows(ident,offset,limit)

    @app.get('/api/backtests/{ident}/metrics')
    def performance(ident:str,request:Request):
        result=request.app.state.store.get_run(ident)
        return {'status':result['status'],'metrics':result['metrics'],'snapshot':result['snapshot']}

    @app.get('/api/live')
    def live(request:Request):return request.app.state.live.status

    @app.get('/api/live/predictions',response_model=RowsView)
    def live_predictions(request:Request,offset:int=Query(0,ge=0),limit:int=Query(500,ge=1,le=5000)):
        return request.app.state.store.rows('live',offset,limit,descending=True)

    @app.websocket('/ws/replay')
    async def replay(ws:WebSocket):
        origin=ws.headers.get('origin')
        if origin and origin not in origins:await ws.close(code=1008);return
        await ws.accept();await Replay(ws,ws.app.state.store,ws.app.state.market,ws.app.state.options).loop()

    @app.websocket('/ws/live')
    async def live_stream(ws:WebSocket):
        origin=ws.headers.get('origin')
        if origin and origin not in origins:await ws.close(code=1008);return
        await ws.accept()
        from fastapi import WebSocketDisconnect
        try:
            while True:
                await ws.send_json({'type':'live',**ws.app.state.live.status})
                await asyncio.sleep(2)
        except (WebSocketDisconnect,RuntimeError):pass

    return app


app=create_app()

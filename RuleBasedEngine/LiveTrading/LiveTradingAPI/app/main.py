import asyncio
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from datetime import date
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from .controller import Controller
from .db import Store, events, fetches, initialize_database, instruments, quotes, signals, trades
from .dhan import BrokerError, Dhan
from .settings import PaperSettings

# HTTP auth URLs and websocket URLs contain secrets. Never enable wire logging.
logging.getLogger('httpx').setLevel(logging.WARNING)
logging.getLogger('httpcore').setLevel(logging.WARNING)
logging.getLogger('websockets').setLevel(logging.WARNING)


def create_app(engine=None, dhan=None, rule_client=None, run_worker=True):
    @asynccontextmanager
    async def lifespan(app):
        actual = engine or await asyncio.to_thread(initialize_database)
        # The single-worker service also takes a DB lifetime lock to prevent two
        # API instances from processing the same account on different machines.
        owner = actual.connect()
        if actual.dialect.name == 'postgresql':
            if not owner.execute(text('SELECT pg_try_advisory_lock(30083009)')).scalar():
                owner.close()
                raise RuntimeError('Another LiveTradingAPI owns the paper account.')
            owner.commit()
        store = Store(actual)
        await asyncio.to_thread(store.backfill_decisions)
        controller = Controller(store, dhan or Dhan(), rule_client)
        app.state.controller = controller
        app.state.store = store
        if run_worker:
            controller.worker = asyncio.create_task(controller.loop())
        try:
            yield
        finally:
            await controller.close()
            if actual.dialect.name == 'postgresql':
                owner.execute(text('SELECT pg_advisory_unlock(30083009)'))
            owner.close()
            if engine is None:
                actual.dispose()

    app = FastAPI(title='NIFTY Live Paper Trading', version='1.0.0', lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=['http://127.0.0.1:3007', 'http://localhost:3007'],
                       allow_methods=['GET', 'POST', 'PUT'], allow_headers=['Content-Type'])

    @app.middleware('http')
    async def local_control_origin(request, call_next):
        origin = request.headers.get('origin')
        if request.method in ('POST', 'PUT', 'DELETE') and origin not in (
                None, 'http://127.0.0.1:3007', 'http://localhost:3007'):
            return JSONResponse(status_code=403, content={'error': 'Untrusted control origin.'})
        return await call_next(request)

    @app.exception_handler(BrokerError)
    async def broker_error(request, exc):
        return JSONResponse(status_code=503, content={'error': str(exc)})

    @app.exception_handler(ValueError)
    async def invalid(request, exc):
        return JSONResponse(status_code=409, content={'error': str(exc)})

    @app.exception_handler(Exception)
    async def failed(request, exc):
        # No raw exception/URLs/credentials returned to the browser.
        return JSONResponse(status_code=503, content={'error': 'Operation failed. Check service/database connectivity.'})

    @app.get('/api/health')
    async def health():
        return {'status': 'ok', 'database': 'live_trading', 'mode': 'paper', 'port': 3008,
                'broker_orders_enabled': False}

    @app.get('/api/status')
    async def status(request: Request):
        return await request.app.state.controller.state()

    @app.post('/api/start')
    async def start(request: Request):
        return await request.app.state.controller.start()

    @app.post('/api/pause')
    async def pause(request: Request):
        return await request.app.state.controller.pause()

    @app.post('/api/paper/close')
    async def close_position(request: Request):
        control = request.app.state.controller
        if not await asyncio.to_thread(control.store.open_trade):
            raise ValueError('No open paper position')
        control.close_requested = True
        await control.monitor_position()
        return {'message': 'Paper close requested; requires a fresh bid with sufficient depth.',
                'status': await control.state()}

    @app.get('/api/settings')
    def settings(request: Request):
        return request.app.state.store.settings()

    @app.put('/api/settings')
    def save_settings(data: PaperSettings, request: Request):
        result = request.app.state.store.settings(data)
        return {'settings': result, 'message': 'Saved for the next new session. Current session and open trades retain their frozen settings.'}

    @app.post('/api/instruments/fetch')
    async def fetch_instruments(request: Request):
        result = await request.app.state.controller.fetch_instruments()
        await request.app.state.controller.emit('status', await request.app.state.controller.state())
        return result

    @app.post('/api/data/check')
    async def check_data(request: Request):
        return await request.app.state.controller.check_data()

    @app.get('/api/instruments/fetches')
    def fetch_history(request: Request):
        return request.app.state.store.rows(fetches, 60)

    @app.get('/api/instruments')
    def instrument_rows(request: Request, fetch_id: int, limit: int = Query(100, ge=1, le=1000),
                        offset: int = Query(0, ge=0), symbol: str = 'NIFTY'):
        with request.app.state.store.engine.connect() as conn:
            query = select(instruments).where(instruments.c.fetch_id == fetch_id)
            if symbol:
                query = query.where(instruments.c.symbol == symbol)
            return [dict(row) for row in conn.execute(query.order_by(instruments.c.id).offset(offset).limit(limit)).mappings()]

    @app.get('/api/candles')
    def candles(request: Request, limit: int = Query(600, ge=1, le=10000)):
        return request.app.state.store.candle_rows(limit=limit)

    @app.get('/api/signals')
    def signal_rows(request: Request, limit: int = Query(200, ge=1, le=2000)):
        return request.app.state.store.rows(signals, limit)

    @app.get('/api/trades')
    def trade_rows(request: Request, limit: int = Query(200, ge=1, le=2000)):
        return request.app.state.store.rows(trades, limit)

    @app.get('/api/decisions')
    def decision_rows(request: Request, signal: str | None = Query(None, pattern='^(CALL|PUT|NO TRADE)$'),
                      status: str | None = None, stage: str | None = None,
                      start: date | None = None, end: date | None = None,
                      search: str | None = Query(None, max_length=200),
                      limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
        if start and end and start > end:
            raise HTTPException(422, 'Start date must not exceed end date')
        return request.app.state.store.decision_page(signal=signal, status=status, stage=stage,
            start=start.isoformat() if start else None, end=end.isoformat() if end else None,
            search=search, limit=limit, offset=offset)

    @app.get('/api/decisions/{ident}')
    def decision_detail(ident: int, request: Request):
        detail = request.app.state.store.decision_detail(ident)
        if detail is None: raise HTTPException(404, 'Decision not found')
        return detail

    @app.get('/api/decisions/{ident}/option-snapshots')
    def decision_option_snapshots(ident: int, request: Request):
        if request.app.state.store.decision_detail(ident) is None:
            raise HTTPException(404, 'Decision not found')
        return request.app.state.store.option_snapshots(ident)

    @app.get('/api/signals/{ident}/snapshots')
    def snapshots(ident: int, request: Request):
        with request.app.state.store.engine.connect() as conn:
            return [dict(row) for row in conn.execute(select(quotes).where(quotes.c.signal_id == ident)
                    .order_by(quotes.c.id).limit(100)).mappings()]

    @app.get('/api/events')
    def event_rows(request: Request):
        return request.app.state.store.rows(events, 100)

    @app.websocket('/ws/live')
    async def stream(ws: WebSocket):
        if ws.headers.get('origin') not in (None, 'http://127.0.0.1:3007', 'http://localhost:3007'):
            await ws.close(code=1008)
            return
        await ws.accept()
        control = ws.app.state.controller
        queue = asyncio.Queue(maxsize=100)
        control.clients.add(queue)
        try:
            await ws.send_json({'type': 'snapshot', 'data': {
                'status': await control.state(),
                'candles': await asyncio.to_thread(control.store.candle_rows),
                'signals': await asyncio.to_thread(control.store.rows, signals),
                'trades': await asyncio.to_thread(control.store.rows, trades)}})
            while True:
                try:
                    message = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    message = {'type': 'heartbeat', 'data': {'at': control.clock().isoformat()}}
                await ws.send_json(message)
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            control.clients.discard(queue)

    return app


app = create_app()

"""Only this database receives writes. Existing historical DB is untouched."""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from threading import RLock

from sqlalchemy import (Boolean, CheckConstraint, Column, Float, ForeignKey, Index,
                        Integer, JSON, MetaData, String, Table, UniqueConstraint,
                        Text, create_engine, func, or_, select, text, update)

from .settings import database_url

metadata = MetaData()
settings_table = Table('engine_settings', metadata, Column('id', Integer, primary_key=True),
    Column('data', JSON, nullable=False))
fetches = Table('instrument_fetches', metadata,
    Column('id', Integer, primary_key=True), Column('date', String(10), unique=True, nullable=False),
    Column('isFetched', Boolean, nullable=False, default=False),
    Column('fetched_at', String), Column('row_count', Integer, default=0), Column('checksum', String))
instruments = Table('instruments', metadata,
    Column('id', Integer, primary_key=True),
    Column('fetch_id', Integer, ForeignKey('instrument_fetches.id'), nullable=False),
    Column('security_id', String, nullable=False), Column('symbol', String),
    Column('expiry', String), Column('strike', Float), Column('option_type', String),
    Column('lot_size', Integer), Column('tick_size', Float), Column('raw', JSON, nullable=False),
    UniqueConstraint('fetch_id', 'security_id'))
sessions = Table('paper_sessions', metadata,
    Column('id', Integer, primary_key=True), Column('date', String(10), unique=True, nullable=False),
    Column('snapshot', JSON, nullable=False), Column('state', JSON, nullable=False),
    Column('created_at', String, nullable=False))
candles = Table('market_candles', metadata,
    Column('timestamp', String, primary_key=True), Column('data', JSON, nullable=False))
ticks = Table('market_ticks', metadata, Column('id', Integer, primary_key=True),
    Column('at', String, nullable=False), Column('security_id', String, nullable=False),
    Column('data', JSON, nullable=False))
signals = Table('directional_signals', metadata,
    Column('id', Integer, primary_key=True), Column('session_id', Integer, ForeignKey('paper_sessions.id'), nullable=False),
    Column('as_of', String, nullable=False), Column('side', String, nullable=False),
    Column('status', String, nullable=False), Column('data', JSON, nullable=False),
    CheckConstraint("side IN ('CALL','PUT')", name='directional_only'),
    UniqueConstraint('session_id', 'as_of'))
trades = Table('paper_trades', metadata,
    Column('id', Integer, primary_key=True), Column('signal_id', Integer, ForeignKey('directional_signals.id'), unique=True),
    Column('status', String, nullable=False), Column('data', JSON, nullable=False),
    Column('net_pnl', Float, nullable=False, default=0))
Index('one_open_paper_trade', trades.c.status, unique=True,
      postgresql_where=trades.c.status == 'OPEN', sqlite_where=trades.c.status == 'OPEN')
quotes = Table('option_snapshots', metadata,
    Column('id', Integer, primary_key=True), Column('signal_id', Integer, ForeignKey('directional_signals.id')),
    Column('at', String, nullable=False), Column('data', JSON, nullable=False))
events = Table('service_events', metadata,
    Column('id', Integer, primary_key=True), Column('at', String, nullable=False),
    Column('code', String, nullable=False), Column('message', String, nullable=False))

# Additive migration: preserve the existing directional ledger and its trade FKs.
decisions = Table('decision_logs', metadata,
    Column('id', Integer, primary_key=True),
    Column('session_id', Integer, ForeignKey('paper_sessions.id'), nullable=False),
    Column('signal_id', Integer, ForeignKey('directional_signals.id'), unique=True),
    Column('as_of', String, nullable=False), Column('kind', String, nullable=False),
    Column('signal', String, nullable=False), Column('status', String, nullable=False),
    Column('failed_stage', String), Column('summary', Text, nullable=False),
    Column('data', JSON, nullable=False), Column('created_at', String, nullable=False),
    Column('updated_at', String, nullable=False),
    CheckConstraint("signal IN ('CALL','PUT','NO TRADE')", name='decision_signal'),
    UniqueConstraint('session_id', 'as_of', 'kind'))
decision_reasons = Table('decision_reasons', metadata,
    Column('id', Integer, primary_key=True),
    Column('decision_id', Integer, ForeignKey('decision_logs.id'), nullable=False),
    Column('stage', String, nullable=False), Column('code', String, nullable=False),
    Column('status', String, nullable=False), Column('side', String),
    Column('message', Text, nullable=False), Column('observed', JSON), Column('expected', JSON),
    Column('at', String, nullable=False))
Index('decision_time', decisions.c.as_of)
Index('decision_reason_parent', decision_reasons.c.decision_id)
decision_snapshots = Table('decision_option_snapshots', metadata,
    Column('id', Integer, primary_key=True),
    Column('decision_id', Integer, ForeignKey('decision_logs.id'), nullable=False),
    Column('kind', String, nullable=False), Column('at', String, nullable=False),
    Column('data', JSON, nullable=False))
Index('decision_snapshot_parent', decision_snapshots.c.decision_id)


def utcnow():
    return datetime.now(timezone.utc).isoformat()


def initialize_database():
    """Idempotent creation; fixed literal DB name, no user-supplied SQL identifier."""
    admin = create_engine(database_url('postgres'), isolation_level='AUTOCOMMIT')
    try:
        with admin.connect() as conn:
            if not conn.execute(text("SELECT 1 FROM pg_database WHERE datname='live_trading'")).scalar():
                conn.execute(text('CREATE DATABASE live_trading'))
    finally:
        admin.dispose()
    engine = create_engine(database_url(), pool_pre_ping=True)
    metadata.create_all(engine)
    return engine


class Store:
    def __init__(self, engine):
        self.engine = engine
        self.lock = RLock()

    @contextmanager
    def transaction(self):
        with self.lock, self.engine.begin() as conn:
            if self.engine.dialect.name == 'postgresql':
                conn.execute(text('SELECT pg_advisory_xact_lock(30083008)'))
            yield conn

    def event(self, code, message):
        # Messages are application-defined. Never pass raw HTTP exceptions/credentials.
        with self.transaction() as conn:
            conn.execute(events.insert().values(at=utcnow(), code=code, message=message))

    def settings(self, new=None):
        from .settings import PaperSettings
        with self.transaction() as conn:
            row = conn.execute(select(settings_table.c.data).where(settings_table.c.id == 1)).scalar()
            if row is None:
                row = PaperSettings().model_dump()
                conn.execute(settings_table.insert().values(id=1, data=row))
            else:
                # Add newly introduced default fields without modifying frozen
                # session snapshots or changing any previously saved value.
                normalized = PaperSettings.model_validate(row).model_dump()
                if normalized != row:
                    row = normalized
                    conn.execute(update(settings_table).where(settings_table.c.id == 1).values(data=row))
            if new is not None:
                row = new.model_dump()
                conn.execute(update(settings_table).where(settings_table.c.id == 1).values(data=row))
            return row

    def rows(self, table, limit=200):
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(select(table).order_by(table.c.id.desc()).limit(limit)).mappings()]

    def fetch_status(self, day):
        with self.engine.connect() as conn:
            row = conn.execute(select(fetches).where(fetches.c.date == str(day))).mappings().first()
            return dict(row) if row else None

    def begin_fetch(self, day):
        with self.transaction() as conn:
            row = conn.execute(select(fetches).where(fetches.c.date == str(day))).mappings().first()
            if row:
                return dict(row)
            ident = conn.execute(fetches.insert().values(date=str(day), isFetched=False, row_count=0)).inserted_primary_key[0]
            return {'id': ident, 'date': str(day), 'isFetched': False}

    def save_instruments(self, header, rows, checksum):
        with self.transaction() as conn:
            existing = conn.execute(select(fetches).where(fetches.c.id == header['id'])).mappings().one()
            if existing['isFetched']:
                return
            for start in range(0, len(rows), 1000):
                batch = [dict(r, fetch_id=header['id']) for r in rows[start:start + 1000]]
                if self.engine.dialect.name == 'postgresql':
                    # One DB round-trip per batch, rather than one per instrument.
                    conn.execute(text('''INSERT INTO instruments
                        (fetch_id,security_id,symbol,expiry,strike,option_type,lot_size,tick_size,raw)
                        SELECT fetch_id,security_id,symbol,expiry,strike,option_type,lot_size,tick_size,raw
                        FROM jsonb_to_recordset(CAST(:rows AS jsonb)) AS x(
                          fetch_id integer,security_id text,symbol text,expiry text,strike double precision,
                          option_type text,lot_size integer,tick_size double precision,raw jsonb)'''),
                        {'rows': json.dumps(batch, allow_nan=False)})
                else:
                    conn.execute(instruments.insert(), batch)
            conn.execute(update(fetches).where(fetches.c.id == header['id']).values(
                isFetched=True, fetched_at=utcnow(), row_count=len(rows), checksum=checksum))

    def contracts(self, fetch_id):
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(select(instruments).where(
                instruments.c.fetch_id == fetch_id, instruments.c.symbol == 'NIFTY',
                instruments.c.option_type.in_(['CE', 'PE']))).mappings()]

    def session(self, day, snapshot=None):
        with self.transaction() as conn:
            row = conn.execute(select(sessions).where(sessions.c.date == str(day))).mappings().first()
            if row:
                return dict(row)
            if snapshot is None:
                return None
            ident = conn.execute(sessions.insert().values(date=str(day), snapshot=snapshot,
                state={}, created_at=utcnow())).inserted_primary_key[0]
            return {'id': ident, 'date': str(day), 'snapshot': snapshot, 'state': {}}

    def save_state(self, session_id, state):
        with self.transaction() as conn:
            conn.execute(update(sessions).where(sessions.c.id == session_id).values(state=state))

    def save_ticks(self, records):
        if records:
            with self.transaction() as conn:
                conn.execute(ticks.insert(), [{'at': r['received_at'], 'security_id': r['security_id'], 'data': r} for r in records])

    def save_candles(self, records):
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert
        if not records:
            return
        insert = pg_insert if self.engine.dialect.name == 'postgresql' else sqlite_insert
        with self.transaction() as conn:
            statement = insert(candles).values([{'timestamp': r['timestamp'], 'data': r} for r in records])
            conn.execute(statement.on_conflict_do_update(index_elements=['timestamp'], set_={'data': statement.excluded.data}))

    def candle_rows(self, start='', limit=600):
        with self.engine.connect() as conn:
            rows = conn.execute(select(candles.c.data).where(candles.c.timestamp >= start)
                                .order_by(candles.c.timestamp.desc()).limit(limit)).scalars().all()
            return list(reversed(rows))

    def add_signal(self, session_id, decision):
        if decision['signal'] not in ('CALL', 'PUT'):
            raise ValueError('Use record_decision for NO TRADE; the trade linkage index is directional only')
        saved, new, _ = self.record_decision(session_id, decision)
        return saved, new

    def record_decision(self, session_id, decision, response=None, kind='RULE'):
        from .audit import rule_reasons
        if decision['signal'] not in ('CALL', 'PUT', 'NO TRADE'):
            raise ValueError('Invalid decision signal')
        as_of = datetime.fromisoformat(decision['as_of']).astimezone(timezone.utc).isoformat()
        # One transaction commits the unified log, reasons and optional trade link.
        with self.transaction() as conn:
            existing = conn.execute(select(decisions).where(decisions.c.session_id == session_id,
                decisions.c.as_of == as_of, decisions.c.kind == kind)).mappings().first()
            if existing:
                saved = conn.execute(select(signals).where(signals.c.id == existing['signal_id'])).mappings().first() if existing['signal_id'] else None
                return dict(saved) if saved else None, False, dict(existing)
            saved = None
            if decision['signal'] in ('CALL', 'PUT'):
                old = conn.execute(select(signals).where(signals.c.session_id == session_id,
                    signals.c.as_of == decision['as_of'])).mappings().first()
                if old:
                    saved = dict(old)
                else:
                    values = dict(session_id=session_id, as_of=decision['as_of'], side=decision['signal'],
                                  status='PENDING', data=decision)
                    ident = conn.execute(signals.insert().values(**values)).inserted_primary_key[0]
                    saved = dict(values, id=ident)
            status = saved['status'] if saved else 'NO_TRADE'
            payload = {'decision': decision, 'response': response or {}}
            summary = '; '.join(decision.get('rejected_conditions', []) or decision.get('reasons', [])) or decision['signal']
            values = dict(session_id=session_id, signal_id=saved['id'] if saved else None,
                          as_of=as_of, kind=kind, signal=decision['signal'], status=status,
                          failed_stage=('RULES' if kind == 'RULE' else kind) if status == 'NO_TRADE' else None,
                          summary=summary, data=payload, created_at=utcnow(), updated_at=utcnow())
            ident = conn.execute(decisions.insert().values(**values)).inserted_primary_key[0]
            if kind == 'RULE':
                self._reasons(conn, ident, rule_reasons(decision, response or {}))
            else:
                from .audit import reason
                self._reasons(conn, ident, [reason(kind, code, 'FAIL', observed=response,
                    message=(response or {}).get('message')) for code in decision.get('reasons', [])])
            return saved, True, dict(values, id=ident)

    @staticmethod
    def _reasons(conn, ident, rows):
        if rows:
            conn.execute(decision_reasons.insert(), [dict(r, decision_id=ident, at=utcnow()) for r in rows])

    def trace(self, signal_id, stage, code, status, message, observed=None, expected=None):
        from .audit import reason
        with self.transaction() as conn:
            ident = conn.execute(select(decisions.c.id).where(decisions.c.signal_id == signal_id)).scalar()
            if ident:
                self._reasons(conn, ident, [reason(stage, code, status, message=message, observed=observed, expected=expected)])

    def decision_trace(self, ident, stage, code, status, message, observed=None, expected=None, side=None):
        from .audit import reason
        with self.transaction() as conn:
            self._reasons(conn, ident, [reason(stage, code, status, message=message,
                observed=observed, expected=expected, side=side)])

    def diagnostic_state(self, ident, status, **details):
        with self.transaction() as conn:
            old = conn.execute(select(decisions.c.data).where(decisions.c.id == ident)).scalar_one()
            previous = old.get('option_diagnostics') or {}
            conn.execute(update(decisions).where(decisions.c.id == ident).values(updated_at=utcnow(),
                data={**old, 'option_diagnostics': {**previous, **details, 'status': status}}))

    def diagnostic_snapshot(self, ident, kind, data):
        with self.transaction() as conn:
            return conn.execute(decision_snapshots.insert().values(decision_id=ident, kind=kind,
                at=utcnow(), data=data)).inserted_primary_key[0]

    def option_snapshots(self, ident):
        with self.engine.connect() as conn:
            return [dict(r) for r in conn.execute(select(decision_snapshots).where(
                decision_snapshots.c.decision_id == ident).order_by(decision_snapshots.c.id)).mappings()]

    def check_report(self, signal_id, attempt, settings):
        from .audit import reason
        with self.transaction() as conn:
            ident = conn.execute(select(decisions.c.id).where(decisions.c.signal_id == signal_id)).scalar()
            if ident:
                self._reasons(conn, ident, [reason('QUOTE_AND_RISK', code, 'PASS' if passed else 'FAIL',
                    observed=attempt, expected=settings) for code, passed in attempt['report']['checks'].items()])

    def backfill_decisions(self):
        # Old NO TRADE decisions were never saved and cannot be reconstructed.
        with self.engine.connect() as conn:
            missing = [dict(r) for r in conn.execute(select(signals).where(~signals.c.id.in_(
                select(decisions.c.signal_id).where(decisions.c.signal_id.is_not(None))))).mappings()]
        for row in missing:
            _, _, log = self.record_decision(row['session_id'], row['data'], {'legacy_import': True})
            from .audit import reason
            with self.transaction() as conn:
                self._reasons(conn, log['id'], [reason('LEGACY_IMPORT', 'DETAILS_NOT_CAPTURED', 'INFO',
                    message='Imported an existing directional record. Full per-check diagnostics were not captured at the time.')])
                if row['status'] != 'PENDING':
                    self._sync_decision(conn, row['id'], row['status'], row['data'])

    def decision_page(self, *, signal=None, status=None, stage=None, start=None, end=None, search=None, limit=50, offset=0):
        query = select(decisions)
        for column, value in ((decisions.c.signal, signal), (decisions.c.status, status), (decisions.c.failed_stage, stage)):
            if value: query = query.where(column == value)
        if start or end:
            from datetime import date, timedelta
            from .settings import IST
            # Stored event times are normalized to UTC for chronological comparisons.
            if start:
                lower = datetime.combine(date.fromisoformat(start), datetime.min.time(), IST).astimezone(timezone.utc).isoformat()
                query = query.where(decisions.c.as_of >= lower)
            if end:
                upper = datetime.combine(date.fromisoformat(end) + timedelta(days=1), datetime.min.time(), IST).astimezone(timezone.utc).isoformat()
                query = query.where(decisions.c.as_of < upper)
        if search:
            pattern = '%' + search.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
            match = select(decision_reasons.c.decision_id).where(or_(
                decision_reasons.c.code.ilike(pattern, escape='\\'), decision_reasons.c.message.ilike(pattern, escape='\\')))
            query = query.where(or_(decisions.c.summary.ilike(pattern, escape='\\'), decisions.c.id.in_(match)))
        with self.engine.connect() as conn:
            total = conn.execute(select(func.count()).select_from(query.subquery())).scalar_one()
            sub = query.subquery()
            counts = dict(conn.execute(select(sub.c.signal, func.count()).group_by(sub.c.signal)).all())
            rows = [dict(r) for r in conn.execute(query.order_by(decisions.c.as_of.desc(), decisions.c.id.desc()).offset(offset).limit(limit)).mappings()]
            # Large raw response stays in detail endpoint only.
            for row in rows: row.pop('data')
            return {'items': rows, 'total': total, 'counts': counts, 'limit': limit, 'offset': offset}

    def decision_detail(self, ident):
        with self.engine.connect() as conn:
            row = conn.execute(select(decisions).where(decisions.c.id == ident)).mappings().first()
            if not row: return None
            result = dict(row)
            result['reasons'] = [dict(r) for r in conn.execute(select(decision_reasons).where(
                decision_reasons.c.decision_id == ident).order_by(decision_reasons.c.id)).mappings()]
            result['session_snapshot'] = conn.execute(select(sessions.c.snapshot).where(sessions.c.id == row['session_id'])).scalar_one()
            trade = conn.execute(select(trades).where(trades.c.signal_id == row['signal_id'])).mappings().first() if row['signal_id'] else None
            result['trade'] = dict(trade) if trade else None
            result['option_snapshots'] = [dict(r) for r in conn.execute(select(
                decision_snapshots.c.id, decision_snapshots.c.kind, decision_snapshots.c.at).where(
                decision_snapshots.c.decision_id == ident).order_by(decision_snapshots.c.id)).mappings()]
            return result

    def update_signal(self, ident, status, data):
        with self.transaction() as conn:
            old = conn.execute(select(signals.c.data).where(signals.c.id == ident)).scalar_one()
            conn.execute(update(signals).where(signals.c.id == ident).values(status=status, data={**old, **data}))
            self._sync_decision(conn, ident, status, {**old, **data})

    def _sync_decision(self, conn, signal_id, status, data):
        from .audit import update_reasons, failure_stage
        row = conn.execute(select(decisions).where(decisions.c.signal_id == signal_id)).mappings().first()
        if not row: return
        failed = (data.get('readiness') or {}).get('rejected', [])
        last_stage = conn.execute(select(decision_reasons.c.stage).where(decision_reasons.c.decision_id == row['id'])
            .order_by(decision_reasons.c.id.desc()).limit(1)).scalar()
        conn.execute(update(decisions).where(decisions.c.id == row['id']).values(status=status,
            failed_stage=failure_stage(status, failed, last_stage) if status in ('REJECTED', 'ERROR', 'INTERRUPTED') else None,
            summary='; '.join(failed) or status, updated_at=utcnow(),
            data={**row['data'], 'execution': data}))
        self._reasons(conn, row['id'], update_reasons(status, data))

    def snapshot(self, signal_id, data):
        with self.transaction() as conn:
            conn.execute(quotes.insert().values(signal_id=signal_id, at=utcnow(), data=data))

    def open_trade(self):
        with self.engine.connect() as conn:
            row = conn.execute(select(trades).where(trades.c.status == 'OPEN')).mappings().first()
            return dict(row) if row else None

    def balance(self):
        with self.engine.connect() as conn:
            pnl = conn.execute(select(func.coalesce(func.sum(trades.c.net_pnl), 0)).where(trades.c.status == 'CLOSED')).scalar()
        return round(50000 + float(pnl), 2)

    def enter(self, signal_id, data):
        with self.transaction() as conn:
            signal = conn.execute(select(signals).where(signals.c.id == signal_id)).mappings().first()
            log = conn.execute(select(decisions).where(decisions.c.signal_id == signal_id)).mappings().first()
            if not signal or not log or signal['side'] not in ('CALL', 'PUT') or log['signal'] != signal['side']:
                raise ValueError('Paper entry requires an actual CALL/PUT decision; diagnostics and NO TRADE cannot enter')
            if data.get('diagnostic_only') or data.get('side', signal['side']) != signal['side']:
                raise ValueError('Diagnostic results and mismatched directions cannot create paper entries')
            if conn.execute(select(trades.c.id).where(trades.c.status == 'OPEN')).first():
                raise ValueError('A paper position is already open')
            ident = conn.execute(trades.insert().values(signal_id=signal_id, status='OPEN', data=data, net_pnl=0)).inserted_primary_key[0]
            return ident

    def exit(self, ident, data):
        with self.transaction() as conn:
            result = conn.execute(update(trades).where(trades.c.id == ident, trades.c.status == 'OPEN').values(
                status='CLOSED', data=data, net_pnl=data['net_pnl']))
            return result.rowcount == 1

    def recover_candidates(self):
        # A candidate interrupted before paper fill must not become a delayed entry.
        with self.transaction() as conn:
            interrupted = conn.execute(select(signals).where(signals.c.status.in_(['PENDING', 'READY']))).mappings().all()
            conn.execute(update(signals).where(signals.c.status.in_(['PENDING', 'READY'])).values(status='INTERRUPTED'))
            for row in interrupted: self._sync_decision(conn, row['id'], 'INTERRUPTED', row['data'])

    def recover_diagnostics(self):
        from .audit import reason
        with self.transaction() as conn:
            query = select(decisions).where(decisions.c.data['option_diagnostics']['status'].as_string().in_(['PENDING', 'RUNNING']))
            for row in conn.execute(query).mappings():
                state = row['data'].get('option_diagnostics') or {}
                if state.get('status') not in ('PENDING', 'RUNNING'): continue
                conn.execute(update(decisions).where(decisions.c.id == row['id']).values(
                    data={**row['data'], 'option_diagnostics': {**state, 'status': 'INTERRUPTED', 'finished_at': utcnow()}}))
                self._reasons(conn, row['id'], [reason('OPTION_DIAGNOSTICS', 'DIAGNOSTICS_INTERRUPTED', 'FAIL',
                    message='Collection was interrupted by a restart. Missing historical snapshots are not fabricated or backfilled.')])

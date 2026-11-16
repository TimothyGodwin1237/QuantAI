"""HTTP adapter for external completed candles; delegates to the existing engine."""
from datetime import datetime
from hashlib import sha256
import json

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select

from .engine import RuleState, STRATEGY_VERSION, prepare, generate_prepared
from .v2 import conditions
from .schemas import Rules
from .storage import revisions


class ClosedMinute(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    timestamp: datetime
    open: float = Field(gt=0)
    high: float = Field(gt=0)
    low: float = Field(gt=0)
    close: float = Field(gt=0)
    volume: float = Field(default=0, ge=0)

    @model_validator(mode='after')
    def valid_candle(self):
        if self.timestamp.tzinfo is None or self.timestamp.second or self.timestamp.microsecond:
            raise ValueError('Candle timestamp must be a timezone-aware minute opening time')
        if self.high < max(self.open, self.close, self.low) or self.low > min(self.open, self.close, self.high):
            raise ValueError('Invalid candle OHLC')
        return self


class SignalRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    config_id: str
    config_version: int = Field(ge=1)
    as_of: datetime
    candles: list[ClosedMinute] = Field(min_length=1, max_length=20000)
    active_until: datetime | None = None

    @model_validator(mode='after')
    def causal(self):
        if self.as_of.tzinfo is None or self.as_of.second or self.as_of.microsecond:
            raise ValueError('as_of must be a timezone-aware minute close')
        if self.as_of > datetime.now(self.as_of.tzinfo):
            raise ValueError('Future decisions are not allowed')
        if self.active_until is not None and self.active_until.tzinfo is None:
            raise ValueError('active_until must include a timezone')
        times = [c.timestamp for c in self.candles]
        if len(set(times)) != len(times):
            raise ValueError('Duplicate candle timestamps')
        if any(t + pd.Timedelta(minutes=1) > self.as_of for t in times):
            raise ValueError('Only candles completed by as_of are allowed')
        return self


def evaluate(data, store, market):
    with store.engine.connect() as conn:
        saved = conn.execute(select(revisions).where(
            revisions.c.config_id == data.config_id,
            revisions.c.version == data.config_version)).mappings().first()
    if saved is None:
        raise LookupError('Frozen rule configuration revision not found')
    config = Rules.model_validate(saved['parameters'])
    cutoff = pd.Timestamp(data.as_of)
    day = cutoff.tz_convert('Asia/Kolkata').normalize()
    # Historical DB is warm-up only. New live prices override matching minutes.
    history = market.load(day, cutoff, config)
    incoming = pd.DataFrame([c.model_dump() for c in data.candles])
    incoming['timestamp'] = pd.to_datetime(incoming.timestamp, utc=True)
    raw = pd.concat([history, incoming], ignore_index=True)
    raw['timestamp'] = pd.to_datetime(raw.timestamp, utc=True)
    raw = raw.loc[raw.timestamp + pd.Timedelta(minutes=1) <= cutoff]
    raw = raw.drop_duplicates('timestamp', keep='last').sort_values('timestamp')
    state = RuleState(active_until=pd.Timestamp(data.active_until) if data.active_until else None)
    bars, quality = prepare(raw, config, observed_at=cutoff)
    current = bars.loc[bars.as_of == cutoff] if not bars.empty else bars
    diagnostics = {'checks_by_direction': {}, 'observed': {}, 'required': config.model_dump(),
                   'active_until_before': state.snapshot()['active_until']}
    if not current.empty:
        row = current.iloc[-1].to_dict()
        diagnostics['checks_by_direction'] = conditions(row, config)
        # Only causal values already used by the shared rule function are exposed.
        diagnostics['observed'] = json.loads(pd.Series(row).to_json(date_format='iso'))
    rows = generate_prepared(bars, config, cutoff, cutoff + pd.Timedelta(microseconds=1), state)
    decision = rows[-1] if rows else {
        'signal': 'NO TRADE', 'as_of': cutoff.isoformat(),
        'reasons': ['NO_COMPLETED_ENTRY_CANDLE'], 'price': None}
    return {'decision': decision, 'rule_state': state.snapshot(), 'data_quality': quality,
            'diagnostics': diagnostics,
            'config_id': data.config_id, 'config_version': data.config_version,
            # Hash the immutable stored snapshot, not Pydantic's numeric coercions
            # (e.g. a stored JSON25 becomes float25.0 during validation).
            'config_hash': sha256(json.dumps(saved['parameters'], sort_keys=True).encode()).hexdigest(),
            'strategy_version': STRATEGY_VERSION}

from datetime import date, datetime
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator

Timeframe = Literal['1m', '3m', '5m', '10m', '15m', '30m']
Horizon = Literal[1, 3, 5, 10, 15, 30]


class Rules(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    candle_timeframe: Timeframe = '1m'
    strategy_version: Literal['v2'] = 'v2'
    entry_timeframe: Timeframe = '1m'
    higher_tf_timeframe: Timeframe = '5m'
    enable_higher_tf_filter: Literal[True] = True
    enable_pullback_entry: Literal[True] = True
    enable_atr_extension_filter: Literal[True] = True
    atr_period: int = Field(default=14, ge=2, le=100)
    max_ema_distance_atr: float = Field(default=.75, gt=0, le=10)
    prediction_horizon_minutes: Horizon = 5
    ema_fast: int = Field(default=9, ge=2, le=199)
    ema_slow: int = Field(default=21, ge=3, le=200)
    adx_period: int = Field(default=14, ge=2, le=100)
    adx_threshold: float = Field(default=25, ge=0, le=100)
    enable_adx_filter: Literal[True] = True
    enable_trend_filter: Literal[True] = True
    allow_overlapping_predictions: bool = False

    @model_validator(mode='after')
    def ordered_emas(self):
        self.candle_timeframe = self.entry_timeframe
        if self.ema_fast >= self.ema_slow:
            raise ValueError('EMA fast must be less than EMA slow')
        return self


class ConfigWrite(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: str = Field(min_length=1, max_length=80)
    parameters: Rules
    expected_version: int | None = None


class ConfigView(BaseModel):
    id: str
    name: str
    version: int
    active: bool
    active_version: int | None = None
    parameters: Rules
    created_at: datetime
    updated_at: datetime


class RunRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    config_id: str
    from_date: date
    to_date: date
    request_key: str = Field(min_length=8, max_length=100)

    @model_validator(mode='after')
    def range_order(self):
        if self.to_date < self.from_date or (self.to_date-self.from_date).days > 2600:
            raise ValueError('Select an ordered range of at most2600 days')
        if self.to_date > datetime.now(ZoneInfo('Asia/Kolkata')).date():
            raise ValueError('Dates cannot be in the future')
        return self


class SignalView(BaseModel):
    timestamp: datetime
    as_of: datetime
    target_timestamp: datetime
    signal: Literal['CALL', 'PUT', 'NO TRADE']
    price: float | None
    ema_fast: float | None
    ema_slow: float | None
    adx: float | None
    atr: float | None = None
    higher_as_of: datetime | None = None
    higher_close: float | None = None
    higher_ema_fast: float | None = None
    higher_ema_slow: float | None = None
    accepted_conditions: list[str] = Field(default_factory=list)
    rejected_conditions: list[str] = Field(default_factory=list)
    reasons: list[str]
    outcome: Literal['correct', 'incorrect', 'unavailable', 'pending', 'not_applicable']
    future_price: float | None = None
    movement: float | None = None


class Message(BaseModel):
    message: str


class RunView(BaseModel):
    storage: Literal['memory'] = 'memory'
    id: str
    config_id: str
    config_version: int
    snapshot: dict
    strategy_version: str
    from_date: date
    to_date: date
    status: str
    progress: float
    error: str | None
    metrics: dict | None
    created_at: datetime
    completed_at: datetime | None


class RowsView(BaseModel):
    rows: list[dict]
    total: int

from pathlib import Path
from zoneinfo import ZoneInfo
import os

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[2]
IST = ZoneInfo('Asia/Kolkata')


def environment():
    return {**dotenv_values(WORKSPACE / 'datasetCollectorAPI' / '.env'),
            **dotenv_values(ROOT / '.env'), **os.environ}


def database_url(database='live_trading'):
    env = environment()
    return URL.create('postgresql+pg8000', username=env.get('DB_USER', 'root'),
                      password=env.get('DB_PASSWORD', 'root'), host=env.get('DB_HOST', 'localhost'),
                      port=int(env.get('DB_PORT', 5432)), database=database)


class PaperSettings(BaseModel):
    model_config = ConfigDict(extra='forbid', allow_inf_nan=False)
    target_rupees: float = Field(default=10, gt=0, le=10000)
    stop_rupees: float = Field(default=5, gt=0, le=10000)
    risk_budget: float = Field(default=500, gt=0, le=50000)
    lots: int = Field(default=1, ge=1, le=10)
    delta_min: float = Field(default=.40, gt=0, lt=1)
    delta_max: float = Field(default=.60, gt=0, le=1)
    max_strike_distance_points: float = Field(default=100, gt=0, le=500)
    max_spread: float = Field(default=.50, gt=0, le=10)
    quote_max_age_seconds: int = Field(default=5, ge=1, le=30)
    signal_max_age_seconds: int = Field(default=60, ge=5, le=120)
    max_greek_age_seconds: int = Field(default=15, ge=3, le=60)
    max_hold_minutes: int = Field(default=5, ge=1, le=30)
    entry_cutoff: str = Field(default='15:15', pattern=r'^\d{2}:\d{2}$')
    exit_cutoff: str = Field(default='15:20', pattern=r'^\d{2}:\d{2}$')
    # Explicit simulation estimates; not broker contract-note reconciliation.
    brokerage_per_order: float = Field(default=20, ge=0, le=1000)
    exchange_rate: float = Field(default=.000495, ge=0, le=.01)
    sebi_rate: float = Field(default=.000001, ge=0, le=.01)
    gst_rate: float = Field(default=.18, ge=0, le=1)
    stamp_buy_rate: float = Field(default=.00003, ge=0, le=.01)
    stt_sell_rate: float = Field(default=.0015, ge=0, le=.01)
    slippage_per_unit: float = Field(default=.05, ge=0, le=10)

    @model_validator(mode='after')
    def coherent(self):
        if self.delta_min > self.delta_max:
            raise ValueError('Minimum delta must not exceed maximum delta')
        for value in (self.entry_cutoff, self.exit_cutoff):
            h, m = map(int, value.split(':'))
            if not (0 <= h < 24 and 0 <= m < 60 and '09:15' <= value <= '15:30'):
                raise ValueError('Cutoffs must be within the regular session')
        if self.entry_cutoff >= self.exit_cutoff:
            raise ValueError('Entry cutoff must precede exit cutoff')
        return self

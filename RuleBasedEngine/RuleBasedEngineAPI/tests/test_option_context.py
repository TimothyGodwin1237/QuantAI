from datetime import date

import pandas as pd
import pytest

from app.options import Options


class Result:
    def __init__(self, value):self.value=value
    def scalar(self):return self.value
    def scalars(self):return self
    def mappings(self):return self
    def all(self):return self.value


class QuoteConnection:
    def __init__(self):self.calls=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def connect(self):return self
    def execute(self,statement,parameters=None):
        sql=str(statement);p=parameters or {};self.calls.append((sql,p))
        if 'SELECT DISTINCT expiry_date' in sql:return Result(date(2026,1,2))
        if 'raw_underlying_candles' in sql:
            days=[date(2025,12,30),date(2025,12,31),date(2026,1,1),date(2026,1,2),date(2026,1,5)]
            return Result([d for d in days if pd.Timestamp(d,tz='Asia/Kolkata')+pd.Timedelta(hours=9,minutes=16)<=p['cutoff']])
        if 'SELECT timestamp,open' in sql:return Result([])
        return Result(None)


def test_context_uses_observed_sessions_and_caps_same_contract_at_expiry():
    db=QuoteConnection()
    result=Options(db).candles('2026-01-01T04:04Z','CALL',26200,context_sessions=2)
    assert result['window_start']=='2025-12-30'
    assert result['window_end']=='2026-01-02' # Monday exists, but this contract expired Friday.
    expiry_query=next(p for sql,p in db.calls if 'SELECT DISTINCT expiry_date' in sql)
    quotes_query=next(p for sql,p in db.calls if 'SELECT timestamp,open' in sql)
    assert expiry_query['at']==pd.Timestamp('2026-01-01T04:04Z')
    assert quotes_query['expiry']==date(2026,1,2)
    assert quotes_query['strike']==26200 and quotes_query['side']=='CALL'
    assert db.calls[0][0]=='SET TRANSACTION READ ONLY'


def test_live_context_and_original_single_day_simulation_bounds_are_preserved():
    cutoff='2026-01-01T04:05Z'
    db=QuoteConnection();options=Options(db)
    bounded=options.candles('2026-01-01T04:04Z','CALL',26200,through=cutoff,context_sessions=2)
    assert bounded['window_end']=='2026-01-01'
    assert next(p for sql,p in db.calls if 'SELECT timestamp,open' in sql)['cutoff']==pd.Timestamp(cutoff)
    db.calls.clear()
    original=options.candles('2026-01-01T04:04Z','CALL',26200)
    assert original['window_start']==original['window_end']=='2026-01-01'
    assert not any('raw_underlying_candles' in sql for sql,_ in db.calls)
    with pytest.raises(ValueError):options.candles('2026-01-01T04:04Z','CALL',26200,context_sessions=3)

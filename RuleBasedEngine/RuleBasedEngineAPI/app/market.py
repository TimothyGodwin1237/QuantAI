"""Read the existing underlying index table; never write market candles."""
from math import ceil

import pandas as pd
from sqlalchemy import text

TZ='Asia/Kolkata'


def bounds(first,last):
    return pd.Timestamp(first,tz=TZ),pd.Timestamp(last,tz=TZ)+pd.Timedelta(days=1)


class Market:
    def __init__(self,engine):self.engine=engine

    def coverage(self):
        with self.engine.connect() as c:
            r=dict(c.execute(text("SELECT COUNT(*) AS rows, MIN(timestamp) AS first, MAX(timestamp) AS last FROM raw_underlying_candles WHERE symbol='NIFTY' AND interval='ONE_MINUTE'")).mappings().one())
        return {**r,'symbol':'NIFTY','instrument':'underlying index (not options)','timezone':TZ,'timestamp_semantics':'minute open',
                'volume_note':'Index volume may be zero/unreliable; volume is not a signal input.'}

    def load(self,start,end,config=None):
        sessions=0
        if config:
            from .engine import warmup_sessions
            sessions=warmup_sessions(config)
        with self.engine.connect() as c:
            # Every transaction touching source data is explicitly read-only.
            c.execute(text('SET TRANSACTION READ ONLY'))
            earliest=start
            if sessions:
                earliest=c.execute(text("""SELECT MIN(day)::timestamp AT TIME ZONE 'Asia/Kolkata' FROM (
                    SELECT DISTINCT (timestamp AT TIME ZONE 'Asia/Kolkata')::date AS day
                    FROM raw_underlying_candles WHERE symbol='NIFTY' AND interval='ONE_MINUTE' AND timestamp<:start
                    AND EXTRACT(ISODOW FROM timestamp AT TIME ZONE 'Asia/Kolkata')<=5
                    AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time>=time '09:15'
                    AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time<time '15:30'
                    AND COALESCE(is_muhurat,false)=false ORDER BY day DESC LIMIT :sessions) dates"""),
                    {'start':start.to_pydatetime(),'sessions':sessions}).scalar() or start
            rows=c.execute(text("""SELECT timestamp,open,high,low,close,volume,is_muhurat FROM raw_underlying_candles
                WHERE symbol='NIFTY' AND interval='ONE_MINUTE' AND timestamp>=:start AND timestamp<:end
                ORDER BY timestamp"""),{'start':earliest,'end':end.to_pydatetime()}).mappings().all()
        data=pd.DataFrame(rows,columns=['timestamp','open','high','low','close','volume','is_muhurat'])
        data['timestamp']=pd.to_datetime(data.timestamp,utc=True)
        for col in ['open','high','low','close','volume']:data[col]=pd.to_numeric(data[col],errors='coerce')
        return data

    def latest(self):
        with self.engine.connect() as c:
            return c.execute(text("SELECT MAX(timestamp) FROM raw_underlying_candles WHERE symbol='NIFTY' AND interval='ONE_MINUTE' AND timestamp<now()-interval '1 minute'")).scalar()

    def sessions(self):
        with self.engine.connect() as c:
            return [str(x) for x in c.execute(text("""SELECT DISTINCT (timestamp AT TIME ZONE 'Asia/Kolkata')::date AS day
                FROM raw_underlying_candles WHERE symbol='NIFTY' AND interval='ONE_MINUTE'
                AND EXTRACT(ISODOW FROM timestamp AT TIME ZONE 'Asia/Kolkata')<=5
                AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time=time '09:15'
                AND COALESCE(is_muhurat,false)=false ORDER BY day""")).scalars()]

"""Read-only option quotes. Execution expiry is known at the closed signal bar."""
from math import floor

import pandas as pd
from sqlalchemy import text

from .market import TZ


class Options:
    def __init__(self,engine):self.engine=engine

    def candles(self,at,side,strike,through=None,context_sessions=0):
        at=pd.Timestamp(at)
        if at.tzinfo is None:raise ValueError('Option timestamp must include a timezone')
        if side not in ('CALL','PUT') or strike<=0 or strike%50:raise ValueError('Select CALL/PUT and a valid NIFTY strike')
        if context_sessions not in (0,1,2):raise ValueError('Chart context supports up to two sessions each side')
        day=at.tz_convert(TZ).date();start=pd.Timestamp(day,tz=TZ)
        end=start+pd.Timedelta(days=1)
        cutoff=pd.Timestamp(through) if through is not None else pd.Timestamp.now(tz='UTC')
        if cutoff.tzinfo is None:raise ValueError('Quote cutoff must include a timezone')
        cutoff=min(cutoff,pd.Timestamp.now(tz='UTC'))
        with self.engine.connect() as c:
            c.execute(text('SET TRANSACTION READ ONLY'))
            expiry=c.execute(text("""SELECT DISTINCT expiry_date FROM raw_option_candles
                WHERE underlying='NIFTY' AND symbol='NIFTY' AND exchange='NSE_FNO'
                AND expiry_flag='WEEK' AND expiry_code=1 AND is_muhurat IS NOT TRUE
                AND timestamp=:at AND strike=:strike AND option_type=:side
                AND expiry_date>=:day ORDER BY expiry_date LIMIT 1"""),
                {'at':at.to_pydatetime(),'strike':strike,'side':side,'day':day}).scalar()
            rows=[]
            if expiry:
                if context_sessions:
                    # Chart-only context. Contract selection above stays pinned to
                    # the signal bar; never stitch strikes/expiries across days.
                    sessions=c.execute(text("""SELECT DISTINCT (timestamp AT TIME ZONE 'Asia/Kolkata')::date AS day
                        FROM raw_underlying_candles WHERE symbol='NIFTY' AND interval='ONE_MINUTE'
                        AND timestamp>=:left AND timestamp<:right AND timestamp + interval '1 minute'<=:cutoff
                        AND EXTRACT(ISODOW FROM timestamp AT TIME ZONE 'Asia/Kolkata')<=5
                        AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time>=time '09:15'
                        AND (timestamp AT TIME ZONE 'Asia/Kolkata')::time<time '15:30'
                        AND COALESCE(is_muhurat,false)=false ORDER BY day"""),
                        {'left':(start-pd.Timedelta(days=21)).to_pydatetime(),
                         'right':(end+pd.Timedelta(days=21)).to_pydatetime(),
                         'cutoff':cutoff.to_pydatetime()}).scalars().all()
                    before=[d for d in sessions if d<day][-context_sessions:]
                    after=[d for d in sessions if d>day][:context_sessions]
                    start=pd.Timestamp(before[0] if before else day,tz=TZ)
                    end=pd.Timestamp(after[-1] if after else day,tz=TZ)+pd.Timedelta(days=1)
                    end=min(end,pd.Timestamp(expiry,tz=TZ)+pd.Timedelta(days=1))
                rows=c.execute(text("""SELECT timestamp,open,high,low,close,volume,open_interest,implied_volatility
                    FROM raw_option_candles WHERE underlying='NIFTY' AND symbol='NIFTY' AND exchange='NSE_FNO'
                    AND expiry_flag='WEEK' AND expiry_code=1 AND is_muhurat IS NOT TRUE
                    AND expiry_date=:expiry AND strike=:strike AND option_type=:side
                    AND timestamp>=:start AND timestamp<:end AND timestamp + interval '1 minute'<=:cutoff
                    ORDER BY timestamp,id"""),{'expiry':expiry,'strike':strike,'side':side,
                    'start':start.to_pydatetime(),'end':end.to_pydatetime(),'cutoff':cutoff.to_pydatetime()}).mappings().all()
        records=[{'timestamp':r['timestamp'].isoformat(),**{k:float(r[k]) if r[k] is not None else None
                  for k in ['open','high','low','close','volume','open_interest','implied_volatility']}} for r in rows]
        return {'symbol':'NIFTY','option_type':side,'strike':strike,'expiry_date':str(expiry) if expiry else None,
                'session_date':str(day),'candles':records,'total_candles':len(records),
                'context_sessions':context_sessions,'window_start':str(start.date()),'window_end':str((end-pd.Timedelta(days=1)).date()),
                'matching_candle':next((r for r in records if pd.Timestamp(r['timestamp'])==at),None),
                'note':'Same contract and expiry observed at the closed signal bar. Completed quotes only; context is limited by available sessions, expiry and replay clock.'}

    def contract(self,signal):
        strike=floor(signal['close']/50+.5)*50
        return self.selected_contract(signal,signal['ai_signal'],strike)

    def selected_contract(self,signal,side,strike,expiry=None):
        # Simulation alone may inspect subsequent prices; never used by rules.
        day=pd.Timestamp(signal['as_of']).tz_convert(TZ).normalize()
        data=self.candles(signal['timestamp'],side,strike,day+pd.Timedelta(days=1))
        if expiry is not None and data['expiry_date']!=expiry:
            raise ValueError('Selected chart contract is unavailable at the signal timestamp')
        entry=pd.Timestamp(signal['as_of']);deadline=day+pd.Timedelta(hours=15,minutes=20)
        return {'strike':strike,'expiry':data['expiry_date'],'rows':[r for r in data['candles']
                if entry<=pd.Timestamp(r['timestamp'])<=deadline]}

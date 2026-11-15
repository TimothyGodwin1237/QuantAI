"""Shared causal rule engine. Outcome prices are attached in a separate pass."""
from dataclasses import asdict, dataclass
from math import isfinite
from math import ceil

import numpy as np
import pandas as pd

from .schemas import Rules

STRATEGY_VERSION='ema-adx-pullback-v2.1'
TZ='Asia/Kolkata'
OHLC=['open','high','low','close']


def warmup_sessions(config):
    frames=[int(config.candle_timeframe[:-1])]
    if config.enable_higher_tf_filter:frames.append(int(config.higher_tf_timeframe[:-1]))
    return max(5,ceil((max(config.ema_slow,config.adx_period*2,config.atr_period)+30)*max(frames)/375)+5)


def clean_minutes(raw):
    data=raw.copy()
    if data.empty:return data,{'raw_rows':0,'retained_rows':0,'rejected_rows':0}
    data['timestamp']=pd.to_datetime(data.timestamp,utc=True)
    if data.timestamp.duplicated().any():raise ValueError('Duplicate minute timestamps in source data')
    data=data.sort_values('timestamp').reset_index(drop=True)
    for col in OHLC:data[col]=pd.to_numeric(data[col],errors='coerce')
    local=data.timestamp.dt.tz_convert(TZ)
    minutes=local.dt.hour*60+local.dt.minute
    valid=np.isfinite(data[OHLC]).all(axis=1)&(data[OHLC]>0).all(axis=1)
    valid &= (data.high>=data[['open','close','low']].max(axis=1))&(data.low<=data[['open','close','high']].min(axis=1))
    valid &= (local.dt.second==0)&(local.dt.microsecond==0)&(local.dt.nanosecond==0)
    valid &= minutes.between(555,929)&(local.dt.day_of_week<5)
    if 'is_muhurat' in data:valid &= ~data.is_muhurat.fillna(False).astype(bool)
    result=data.loc[valid].copy()
    if 'volume' not in result:result['volume']=np.nan
    result['volume']=pd.to_numeric(result.volume,errors='coerce')
    result.loc[~np.isfinite(result.volume)|(result.volume<0),'volume']=np.nan
    return result.reset_index(drop=True),{'raw_rows':len(data),'retained_rows':int(valid.sum()),'rejected_rows':int((~valid).sum()),
        'regular_session':'Mon-Fri09:15–15:30IST, explicit Muhurat excluded; holidays represented by absent sessions'}


def aggregate(raw,config,observed_at=None):
    data,quality=clean_minutes(raw)
    columns=['timestamp','as_of','open','high','low','close','volume','complete','missing_minutes','session']
    if data.empty:return pd.DataFrame(columns=columns),quality
    now=pd.Timestamp(observed_at) if observed_at is not None else data.timestamp.max()+pd.Timedelta(minutes=1)
    if now.tzinfo is None:raise ValueError('observed_at must be timezone-aware')
    # Never use the current unclosed minute, even if already present in the DB.
    data=data.loc[data.timestamp+pd.Timedelta(minutes=1)<=now].copy()
    if data.empty:return pd.DataFrame(columns=columns),quality
    tf=int(config.candle_timeframe[:-1]);local=data.timestamp.dt.tz_convert(TZ)
    data['session']=local.dt.strftime('%Y-%m-%d')
    data['bucket']=((local.dt.hour*60+local.dt.minute-555)//tf).astype(int)
    group=data.groupby(['session','bucket'],sort=True)
    result=group.agg(open=('open','first'),high=('high','max'),low=('low','min'),close=('close','last'),
                     count=('timestamp','size'),volume=('volume','sum'),valid_volume=('volume','count')).reset_index()
    scheduled=pd.MultiIndex.from_product([sorted(data.session.unique()),range(375//tf)],names=['session','bucket'])
    result=result.set_index(['session','bucket']).reindex(scheduled).reset_index()
    result['count']=result['count'].fillna(0).astype(int)
    result['valid_volume']=result['valid_volume'].fillna(0).astype(int)
    result.loc[result.valid_volume!=result['count'],'volume']=np.nan
    start=pd.to_datetime(result.session).dt.tz_localize(TZ)+pd.Timedelta(minutes=555)+pd.to_timedelta(result.bucket*tf,unit='min')
    result['timestamp']=start.dt.tz_convert('UTC');result['as_of']=result.timestamp+pd.Timedelta(minutes=tf)
    end=pd.to_datetime(result.session).dt.tz_localize(TZ)+pd.Timedelta(minutes=930)
    result=result.loc[(result.as_of<=now)&(result.as_of<=end)].copy()
    result['complete']=result['count']==tf;result['missing_minutes']=tf-result['count']
    # Incomplete buckets are markers only: never expose their OHLC to indicators/rules.
    result.loc[~result.complete,OHLC+['volume']]=np.nan
    quality['incomplete_buckets']=int((~result.complete).sum())
    return result[columns].reset_index(drop=True),quality


def wilder(values,period):
    """Wilder mean: arithmetic seed, then (prior*(n-1)+current)/n."""
    values=np.asarray(values,dtype=float);out=np.full(len(values),np.nan)
    if len(values)>=period:
        out[period-1]=values[:period].mean()
        for i in range(period,len(values)):out[i]=(out[i-1]*(period-1)+values[i])/period
    return out


def adx(high,low,close,period):
    high,low,close=[np.asarray(v,float) for v in (high,low,close)]
    out=np.full(len(close),np.nan)
    if len(close)<2*period:return out
    up=np.diff(high);down=-np.diff(low)
    plus=np.where((up>down)&(up>0),up,0.);minus=np.where((down>up)&(down>0),down,0.)
    tr=np.maximum(high[1:]-low[1:],np.maximum(abs(high[1:]-close[:-1]),abs(low[1:]-close[:-1])))
    atr=wilder(tr,period);p=wilder(plus,period);m=wilder(minus,period)
    denominator=p+m
    dx=np.divide(100*abs(p-m),denominator,out=np.zeros(len(p)),where=denominator>0)
    dx[~np.isfinite(atr)]=np.nan
    smoothed=wilder(dx[period-1:],period)
    out[period:]=smoothed
    return out


def atr(high,low,close,period):
    high,low,close=[np.asarray(v,float) for v in (high,low,close)]
    out=np.full(len(close),np.nan)
    if len(close)<2:return out
    tr=np.maximum(high[1:]-low[1:],np.maximum(abs(high[1:]-close[:-1]),abs(low[1:]-close[:-1])))
    out[1:]=wilder(tr,period)
    return out


def _indicator_window(bars,config):
    result=bars.copy()
    for key in ['ema_fast','ema_slow','adx']:result[key]=np.nan
    if result.empty:return result
    # Keep warmup across ordinary session closures, reset on a missing bucket/minute.
    same=result.session.eq(result.session.shift())
    expected=result.timestamp.shift()+pd.Timedelta(minutes=int(config.candle_timeframe[:-1]))
    breaks=~result.complete|~result.complete.shift(fill_value=False)|(same & result.timestamp.ne(expected))
    local_start=result.timestamp.dt.tz_convert(TZ)
    current_offset=local_start.dt.hour*60+local_start.dt.minute-555
    # A truncated prior session or absent opening bucket cannot silently provide warmup.
    timeframe=int(config.candle_timeframe[:-1])
    last_start=(375//timeframe-1)*timeframe
    breaks |= ~same & ((current_offset!=0)|(current_offset.shift().fillna(last_start)!=last_start))
    result['segment']=breaks.cumsum()
    for _,part in result.loc[result.complete].groupby('segment'):
        idx=part.index
        result.loc[idx,'ema_fast']=part.close.ewm(span=config.ema_fast,adjust=False,min_periods=config.ema_fast).mean()
        result.loc[idx,'ema_slow']=part.close.ewm(span=config.ema_slow,adjust=False,min_periods=config.ema_slow).mean()
        result.loc[idx,'adx']=adx(part.high,part.low,part.close,config.adx_period)
        result.loc[idx,'atr']=atr(part.high,part.low,part.close,config.atr_period)
    return result


def indicators(bars,config):
    """Seed each session using the same fixed preceding-session window.

    EMA and Wilder smoothing otherwise depend on how much history a caller
    happens to request. Daily fixed seeding makes bounded live warmup exactly
    match long historical runs without resetting the indicators every morning.
    """
    if bars.empty:return _indicator_window(bars,config)
    sessions=list(bars.session.unique());count=warmup_sessions(config);pieces=[]
    day_indices={day:np.flatnonzero(bars.session.to_numpy()==day) for day in sessions}
    for i,day in enumerate(sessions):
        left=day_indices[sessions[max(0,i-count)]][0];right=day_indices[day][-1]+1
        calculated=_indicator_window(bars.iloc[left:right],config)
        pieces.append(calculated.loc[calculated.session==day])
    result=pd.concat(pieces).sort_index()
    return result


def finite(value):return value is not None and isfinite(float(value))


@dataclass
class RuleState:
    active_until: pd.Timestamp | None = None

    def snapshot(self):
        value=asdict(self)
        value['active_until']=self.active_until.isoformat() if self.active_until is not None else None
        return value

    @classmethod
    def restore(cls,value):
        data=dict(value or {})
        if data.get('active_until'):data['active_until']=pd.Timestamp(data['active_until'])
        return cls(**data)


def decide(row,config,state):
    from .v2 import decide_v2
    return decide_v2(row,config,state)


def generate(raw,config,start=None,end=None,observed_at=None,state=None):
    bars,quality=prepare(raw,config,observed_at)
    return generate_prepared(bars,config,start,end,state),quality


def prepare(raw,config,observed_at=None,cache=None):
    """Reusable, causal entry/HTF features. Cache is scoped to one immutable raw input."""
    cache={} if cache is None else cache
    key=(config.candle_timeframe,config.ema_fast,config.ema_slow,config.adx_period,
         config.atr_period,config.strategy_version,
         config.higher_tf_timeframe if config.enable_higher_tf_filter else None)
    if key in cache:return cache[key]
    bars,quality=aggregate(raw,config,observed_at);bars=indicators(bars,config)
    if config.enable_higher_tf_filter and not bars.empty:
        from .v2 import attach_higher
        bars=attach_higher(raw,bars,config,observed_at)
    cache[key]=(bars,quality)
    return bars,quality


def generate_prepared(bars,config,start=None,end=None,state=None):
    """Shared decision pass; callers must prepare causal bars with this config.

    Live and backtest both use generate() above.
    """
    state=state or RuleState();records=[]
    # Warmup indicators are computed, but warmup candles never acquire an active prediction.
    if start is not None:bars=bars.loc[bars.as_of>=pd.Timestamp(start)]
    if end is not None:bars=bars.loc[bars.as_of<pd.Timestamp(end)]
    for row in bars.to_dict('records'):
        signal,reasons=decide(row,config,state)
        r={k:(float(row[k]) if finite(row[k]) else None) for k in OHLC+['volume','ema_fast','ema_slow','adx']}
        r.update(timestamp=row['timestamp'].isoformat(),as_of=row['as_of'].isoformat(),
            target_timestamp=(row['as_of']+pd.Timedelta(minutes=config.prediction_horizon_minutes)).isoformat(),
            signal=signal,reasons=reasons,price=r['close'],complete=bool(row['complete']),missing_minutes=int(row['missing_minutes']),
            outcome='pending' if signal!='NO TRADE' else 'not_applicable',future_price=None,movement=None,
            candle_timeframe=config.candle_timeframe,prediction_horizon_minutes=config.prediction_horizon_minutes)
        for key in ['atr','higher_close','higher_ema_fast','higher_ema_slow']:
            r[key]=float(row[key]) if finite(row.get(key)) else None
        r['higher_as_of']=pd.Timestamp(row['higher_as_of']).isoformat() if pd.notna(row.get('higher_as_of')) else None
        r['accepted_conditions']=row.get('accepted_conditions',[])
        r['rejected_conditions']=row.get('rejected_conditions',[])
        r['strategy_version']='v2'
        records.append(r)
    return records


def score(records,raw,observed_at=None):
    """Labels/outcomes never enter generate(). Require exact target and full path."""
    data,_=clean_minutes(raw)
    now=pd.Timestamp(observed_at) if observed_at is not None else (data.timestamp.max()+pd.Timedelta(minutes=1) if len(data) else pd.Timestamp.now(tz='UTC'))
    data=data.loc[data.timestamp+pd.Timedelta(minutes=1)<=now]
    index=pd.DatetimeIndex(data.timestamp)
    if not records:return []
    times=pd.DatetimeIndex(pd.to_datetime([r['as_of'] for r in records],utc=True))
    targets=pd.DatetimeIndex(pd.to_datetime([r['target_timestamp'] for r in records],utc=True))
    first=index.get_indexer(times);last=index.get_indexer(targets-pd.Timedelta(minutes=1))
    horizon=np.asarray((targets-times)/pd.Timedelta(minutes=1),int)
    available=(first>=0)&(last>=0)&(last-first==horizon-1)
    future=data.close.to_numpy(float)
    output=[]
    for i,original in enumerate(records):
        r=dict(original)
        if r['signal']=='NO TRADE':output.append(r);continue
        if targets[i]>now:r['outcome']='pending';output.append(r);continue
        if not available[i]:r['outcome']='unavailable';output.append(r);continue
        value=float(future[last[i]]);change=value-r['price']
        r.update(future_price=value,movement=change,outcome='correct' if (change>0 if r['signal']=='CALL' else change<0) else 'incorrect')
        r['opposite_direction']=bool(change<0 if r['signal']=='CALL' else change>0)
        r['unchanged']=bool(change==0)
        output.append(r)
    return output

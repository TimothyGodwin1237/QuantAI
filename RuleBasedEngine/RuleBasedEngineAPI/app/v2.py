"""Explainable V2 filters; shared by historical and live decisions."""
import pandas as pd



def attach_higher(raw,bars,config,observed_at):
    from .engine import aggregate,indicators
    higher_config=config.model_copy(update={'entry_timeframe':config.higher_tf_timeframe,
        'candle_timeframe':config.higher_tf_timeframe})
    higher,_=aggregate(raw,higher_config,observed_at)
    higher=indicators(higher,higher_config)
    columns=['as_of','session','close','ema_fast','ema_slow','complete']
    higher=higher[columns].rename(columns={k:'higher_'+k for k in columns if k!='session'})
    # Include incomplete markers in the backward join: a missing latest HTF bar
    # must veto, never fall back silently to an older valid candle.
    return pd.merge_asof(bars.sort_values('as_of'),higher.sort_values('higher_as_of'),
                         left_on='as_of',right_on='higher_as_of',by='session',direction='backward',allow_exact_matches=True)


def conditions(row,config):
    """Evaluate both sides without cooldown; supports unbiased rejection diagnostics."""
    from .engine import finite,TZ
    common={};sides={}
    t=pd.Timestamp(row['as_of']);target=t+pd.Timedelta(minutes=config.prediction_horizon_minutes)
    common['COMPLETE_ENTRY_CANDLE']=bool(row['complete'])
    common['HORIZON_INSIDE_SESSION']=target<=t.tz_convert(TZ).normalize()+pd.Timedelta(minutes=930)
    common['ENTRY_INDICATORS_READY']=all(finite(row.get(k)) for k in ['ema_fast','ema_slow','adx'])
    for side,sign in [('CALL',1),('PUT',-1)]:
        check=dict(common)
        check['PRICE_VS_FAST_EMA']=finite(row.get('close')) and finite(row.get('ema_fast')) and sign*(row['close']-row['ema_fast'])>0
        if config.enable_trend_filter:check['ENTRY_EMA_TREND']=common['ENTRY_INDICATORS_READY'] and sign*(row['ema_fast']-row['ema_slow'])>0
        if config.enable_adx_filter:check['ADX_STRENGTH']=finite(row.get('adx')) and row['adx']>config.adx_threshold
        if config.enable_higher_tf_filter:
            ready=bool(row.get('higher_complete') is True or row.get('higher_complete')==True) and all(finite(row.get(k)) for k in ['higher_close','higher_ema_fast','higher_ema_slow'])
            check['COMPLETED_HIGHER_TREND']=ready and sign*(row['higher_ema_fast']-row['higher_ema_slow'])>0 and sign*(row['higher_close']-row['higher_ema_slow'])>0
        if config.enable_pullback_entry:
            key='low' if sign==1 else 'high'
            check['PULLBACK_RECOVERY']=all(finite(row.get(k)) for k in [key,'open','close','ema_fast']) and sign*(row[key]-row['ema_fast'])<=0 and sign*(row['close']-row['ema_fast'])>0 and sign*(row['close']-row['open'])>0
        if config.enable_atr_extension_filter:
            check['ATR_EXTENSION']=finite(row.get('atr')) and row['atr']>0 and finite(row.get('close')) and finite(row.get('ema_fast')) and 0<=sign*(row['close']-row['ema_fast'])<=config.max_ema_distance_atr*row['atr']
        sides[side]=check
    return sides


def decide_v2(row,config,state):
    checks=conditions(row,config)
    qualified=[side for side,c in checks.items() if all(c.values())]
    preferred='CALL' if row.get('close',0)>row.get('ema_fast',float('inf')) else 'PUT'
    chosen=qualified[0] if len(qualified)==1 else preferred
    accepted=[k for k,v in checks[chosen].items() if v]
    rejected=[k for k,v in checks[chosen].items() if not v]
    t=pd.Timestamp(row['as_of'])
    if not config.allow_overlapping_predictions and state.active_until is not None and t<state.active_until:
        rejected.append('OVERLAPPING_PREDICTION')
    row['accepted_conditions']=accepted;row['rejected_conditions']=rejected
    if len(qualified)!=1 or rejected:return 'NO TRADE',rejected or ['AMBIGUOUS_DIRECTION']
    target=t+pd.Timedelta(minutes=config.prediction_horizon_minutes)
    state.active_until=max(state.active_until,target) if state.active_until is not None else target
    return chosen,accepted

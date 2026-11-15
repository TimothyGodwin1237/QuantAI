"""Precision denominators never contain NO TRADE or unavailable outcomes."""
from math import sqrt

import numpy as np
import pandas as pd


def wilson(correct,total):
    if not total:return None
    z=1.959963984540054;p=correct/total;denom=1+z*z/total
    center=(p+z*z/(2*total))/denom;spread=z*sqrt(p*(1-p)/total+z*z/(4*total*total))/denom
    return [max(0.,center-spread),min(1.,center+spread)]


def summary(records,bootstrap=True):
    calls=[r for r in records if r['signal']=='CALL'];puts=[r for r in records if r['signal']=='PUT']
    emitted=calls+puts;evaluated=[r for r in emitted if r['outcome'] in ['correct','incorrect']]
    correct=sum(r['outcome']=='correct' for r in evaluated)
    ratio=lambda a,b:a/b if b else None
    def side(rows):
        e=[r for r in rows if r['outcome'] in ['correct','incorrect']];c=sum(r['outcome']=='correct' for r in e)
        return {'signals':len(rows),'evaluated':len(e),'correct':c,'incorrect':len(e)-c,'precision':ratio(c,len(e)),'wilson95':wilson(c,len(e))}
    max_correct=max_incorrect=current_correct=current_incorrect=0
    for r in records:
        if r['outcome'] not in ['correct','incorrect']:continue
        current_correct=current_correct+1 if r['outcome']=='correct' else 0
        current_incorrect=current_incorrect+1 if r['outcome']=='incorrect' else 0
        max_correct=max(max_correct,current_correct);max_incorrect=max(max_incorrect,current_incorrect)
    observed_days=sorted({str(pd.Timestamp(r['as_of']).tz_convert('Asia/Kolkata').date()) for r in records})
    result={'prediction_count':len(records),'call_count':len(calls),'put_count':len(puts),'no_trade_count':len(records)-len(emitted),
        'directional_count':len(emitted),'evaluated_count':len(evaluated),'unavailable_count':sum(r['outcome']=='unavailable' for r in emitted),
        'pending_count':sum(r['outcome']=='pending' for r in emitted),'correct_count':correct,'incorrect_count':len(evaluated)-correct,
        'opposite_count':sum(bool(r.get('opposite_direction')) for r in evaluated),'unchanged_count':sum(bool(r.get('unchanged')) for r in evaluated),
        'directional_precision':ratio(correct,len(evaluated)),'call':side(calls),'put':side(puts),
        'coverage':ratio(len(emitted),len(records)),'no_trade_rate':ratio(len(records)-len(emitted),len(records)),
        'complete_candle_count':sum(r.get('complete',False) for r in records),
        'average_nifty_movement':float(np.mean([r['movement'] for r in evaluated])) if evaluated else None,
        'average_direction_adjusted_movement':float(np.mean([r['movement']*(1 if r['signal']=='CALL' else -1) for r in evaluated])) if evaluated else None,
        'max_consecutive_correct':max_correct,'max_consecutive_incorrect':max_incorrect,
        'wilson95':wilson(correct,len(evaluated)),'observed_sessions':len(observed_days),
        'signals_per_observed_session':ratio(len(emitted),len(observed_days)),
        'accuracy_goal_met_numerically':bool(evaluated and correct/len(evaluated)>=.8),
        'evidence_note':'Directional correctness is not option profitability. Intervals do not adjust for configuration selection. Coverage denominator includes all closed aggregate decisions, including warmup and incomplete markers.'}
    if bootstrap:
        counts=np.zeros((len(observed_days),2));indices={d:i for i,d in enumerate(observed_days)}
        for r in evaluated:
            day=str(pd.Timestamp(r['as_of']).tz_convert('Asia/Kolkata').date());counts[indices[day]] += [r['outcome']=='correct',1]
        samples=[];rng=np.random.default_rng(42)
        if evaluated:
            for _ in range(1000):
                picked=counts[rng.integers(0,len(counts),len(counts))].sum(0)
                if picked[1]:samples.append(float(picked[0]/picked[1]))
        result['day_block_bootstrap95']=np.quantile(samples,[.025,.975]).tolist() if samples else None
        result['bootstrap_seed']=42
    return result


def metrics(records):
    result=summary(records)
    functions={'daily':lambda r:pd.Timestamp(r['as_of']).tz_convert('Asia/Kolkata').strftime('%Y-%m-%d'),
        'monthly':lambda r:pd.Timestamp(r['as_of']).tz_convert('Asia/Kolkata').strftime('%Y-%m'),
        'trading_hour':lambda r:pd.Timestamp(r['as_of']).tz_convert('Asia/Kolkata').strftime('%H'),
        'timeframe':lambda r:r['candle_timeframe'],'horizon':lambda r:str(r['prediction_horizon_minutes'])}
    for name,key in functions.items():
        groups={}
        for r in records:groups.setdefault(key(r),[]).append(r)
        result[name]={group:summary(rows,False) for group,rows in sorted(groups.items())}
    return result

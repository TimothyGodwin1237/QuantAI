import numpy as np
import pandas as pd
from tqdm.auto import tqdm

def subset_check(actual, expected, path='root'):
    """Check independently reconstructed values, allowing additional prose fields."""
    if isinstance(expected,dict):
        if not isinstance(actual,dict):
            raise AssertionError(f'{path}: expected mapping')
        for key,value in expected.items():
            if key not in actual:
                raise AssertionError(f'{path}.{key}: missing')
            subset_check(actual[key],value,f'{path}.{key}')
    elif isinstance(expected,list):
        if not isinstance(actual,list) or len(actual)!=len(expected):
            raise AssertionError(f'{path}: list length differs')
        for index,value in enumerate(expected):
            subset_check(actual[index],value,f'{path}[{index}]')
    elif isinstance(expected,(float,np.floating)):
        if actual is None or not np.isclose(actual,expected,rtol=1e-9,atol=1e-10):
            raise AssertionError(f'{path}: {actual} != {expected}')
    elif actual!=expected:
        raise AssertionError(f'{path}: {actual} != {expected}')


def independent_clock(timestamps):
    times = pd.DatetimeIndex(pd.to_datetime(timestamps, utc=True))
    if times.hasnans or not times.is_unique or not times.is_monotonic_increasing:
        raise ValueError('Expected complete, unique, chronological timestamps')
    nanos = times.as_unit('ns').asi8
    if np.any(nanos % 60_000_000_000):
        raise ValueError('Expected minute candle-open timestamps')
    local = times.tz_convert('Asia/Kolkata')
    minute = np.asarray(local.hour * 60 + local.minute)
    return times, nanos, np.asarray(local.strftime('%Y-%m-%d')), minute


def independent_deduplicate(timestamps, predictions, horizon=24):
    times, nanos, dates, minute = independent_clock(timestamps)
    pred = np.asarray(predictions)
    if pred.shape != (len(times),) or not np.isin(pred, [0, 1, 2]).all():
        raise ValueError('Aligned CALL/PUT/NO_TRADE predictions required')
    if isinstance(horizon, bool) or not isinstance(horizon, int) or horizon < 1:
        raise ValueError('Positive integer horizon required')
    output = np.full(len(times), 2, dtype=np.int8)
    until = None
    for i in tqdm(range(len(times)), desc='Verify event spacing', disable=len(times)<10000, leave=False):
        regular = 555 <= minute[i] < 930
        if i == 0 or dates[i] != dates[i-1] or nanos[i] != nanos[i-1] + 60_000_000_000 or not regular:
            until = None
        if regular and pred[i] != 2 and (until is None or nanos[i] >= until):
            output[i] = pred[i]
            until = nanos[i] + horizon * 60_000_000_000
    return output


def independent_cusum(frame):
    """Prior-ATR normalized close CUSUM, then 24-minute causal event spacing."""
    times, nanos, dates, minute = independent_clock(frame.timestamp)
    price, atr = frame.close.to_numpy(float), frame.atr_pct.to_numpy(float)
    raw = np.full(len(frame), 2, dtype=np.int8)
    up = down = 0.
    for i in tqdm(range(1, len(frame)), desc='Verify causal CUSUM', disable=len(frame)<10000, leave=False):
        valid = (dates[i] == dates[i-1] and nanos[i] == nanos[i-1] + 60_000_000_000
                 and 555 <= minute[i] < 930 and 555 <= minute[i-1] < 930
                 and np.isfinite([price[i], price[i-1], atr[i-1]]).all()
                 and price[i] > 0 and price[i-1] > 0 and atr[i-1] > 0)
        if not valid:
            up = down = 0.
            continue
        change = (price[i] / price[i-1] - 1) / atr[i-1]
        up = max(0., up + change)
        down = min(0., down + change)
        if up >= 2.5:
            raw[i] = 0
            up = down = 0.
        elif down <= -2.5:
            raw[i] = 1
            up = down = 0.
    return raw, independent_deduplicate(times, raw, 24)


def independent_expansion(frame, sessions, positions=None):
    """Separate supervised large-excursion target; primary labels stay untouched."""
    times, nanos, dates, minute = independent_clock(frame.timestamp)
    close, atr = frame.close.to_numpy(float), frame.atr_pct.to_numpy(float)
    groups = np.asarray(sessions)
    if groups.shape != (len(frame),):
        raise ValueError('Sessions must align with candles')
    positions = np.arange(len(frame)) if positions is None else np.asarray(positions)
    if positions.ndim != 1 or not np.issubdtype(positions.dtype, np.integer):
        raise ValueError('Integer positions required')
    labels = np.full(len(positions), -1, dtype=np.int8)
    for offset, i in enumerate(tqdm(positions, desc='Verify auxiliary labels', disable=len(positions)<10000, leave=False)):
        right = i + 30
        if i < 0 or right >= len(frame):
            continue
        if (groups[right] != groups[i] or dates[right] != dates[i]
                or not 555 <= minute[i] < 930 or not 555 <= minute[right] < 930
                or not np.all(np.diff(nanos[i:right+1]) == 60_000_000_000)):
            continue
        if not (np.isfinite(close[i:right+1]).all() and np.min(close[i:right+1]) > 0
                and np.isfinite(atr[i]) and atr[i] > 0):
            continue
        threshold = max(.0015, 3 * atr[i])
        labels[offset] = int(any(abs(close[j] / close[i] - 1) >= threshold for j in range(i+1, right+1)))
    return labels


def independent_options_context(timestamps, snapshots, *, cutoff=None):
    """Reconstruct raw paired-contract ratios and lag with binary search.

    This does not call the SQL cache's snapshot validator or merge-asof join.
    Stored feature columns and stored validity flags are not trusted.
    """
    names = ['option_volume_imbalance','option_oi_imbalance','option_premium_body_difference']
    times, nanos, dates, minute = independent_clock(timestamps)
    source, source_nanos, source_dates, source_minute = independent_clock(snapshots.timestamp)
    cutoff = pd.Timestamp('2026-01-01T00:00:00+05:30') if cutoff is None else cutoff
    if len(times) and times.max() >= cutoff or len(source) and source.max() >= cutoff:
        raise ValueError('Inspected 2026 data is excluded from research')
    expiry = pd.to_datetime(snapshots.expiry_date, errors='coerce')
    fields = ['selected_rows','call_rows','put_rows','strike_count','paired_strikes','valid_rows',
              'call_volume','put_volume','call_oi','put_oi','call_body_mean','put_body_mean']
    numbers = snapshots[fields].to_numpy(float)
    valid = np.isfinite(numbers).all(axis=1)
    for name, count in dict(selected_rows=22,call_rows=11,put_rows=11,strike_count=11,paired_strikes=11,valid_rows=22).items():
        valid &= snapshots[name].to_numpy(float) == count
    valid &= np.asarray(expiry.notna()) & np.asarray(expiry.dt.strftime('%Y-%m-%d').fillna('') >= source_dates)
    valid &= (source_minute >= 555) & (source_minute < 930)
    call_v, put_v, call_oi, put_oi = (snapshots[k].to_numpy(float) for k in ['call_volume','put_volume','call_oi','put_oi'])
    valid &= (call_v >= 0) & (put_v >= 0) & (call_oi >= 0) & (put_oi >= 0) & (call_v+put_v > 0) & (call_oi+put_oi > 0)
    ratios = np.full((len(source),3),np.nan)
    ratios[valid,0]=(call_v[valid]-put_v[valid])/(call_v[valid]+put_v[valid])
    ratios[valid,1]=(call_oi[valid]-put_oi[valid])/(call_oi[valid]+put_oi[valid])
    ratios[valid,2]=(snapshots.call_body_mean-snapshots.put_body_mean).to_numpy(float)[valid]
    index=np.searchsorted(source_nanos,nanos-60_000_000_000,side='right')-1
    output=np.full((len(times),3),np.nan)
    available=np.zeros(len(times),dtype=bool)
    ages=np.full(len(times),np.nan)
    sources=np.full(len(times),np.datetime64('NaT','ns'),dtype='datetime64[ns]')
    for i in tqdm(np.flatnonzero(index>=0),desc='Verify option lag',disable=len(times)<10000,leave=False):
        selected=index[i]
        age=(nanos[i]-source_nanos[selected])/60_000_000_000
        if age>2:
            continue
        ages[i]=age
        sources[i]=source_nanos[selected].astype('datetime64[ns]')
        if valid[selected] and 1<=age<=2 and dates[i]==source_dates[selected] and 555<=minute[i]<930:
            output[i]=ratios[selected]
            available[i]=True
    result=pd.DataFrame(output,columns=names)
    result['option_context_available']=available
    result['options_source_timestamp']=pd.to_datetime(sources,utc=True)
    result['options_age_minutes']=ages
    return result


def independent_frequency(timestamps, predictions, raw_predictions, exposure_timestamps):
    """Calendar-date exposure includes warmup and zero-event observed sessions."""
    times, _, dates, minutes = independent_clock(timestamps)
    exposed, _, exposure_dates, exposure_minutes = independent_clock(exposure_timestamps)
    if len(exposed.get_indexer(times)) and np.any(exposed.get_indexer(times) < 0):
        raise ValueError('Prediction rows must be in observed exposure')
    prediction = np.asarray(predictions)
    raw = np.asarray(raw_predictions)
    if prediction.shape != (len(times),) or raw.shape != prediction.shape or not np.isin(raw,[0,1,2]).all():
        raise ValueError('Aligned prediction arrays required')
    events = independent_deduplicate(times, prediction, 24)
    regular = (minutes >= 555) & (minutes < 930)
    exposure_regular = (exposure_minutes >= 555) & (exposure_minutes < 930)
    days = sorted(set(exposure_dates[exposure_regular]))
    records = []
    for date in days:
        rows = regular & (dates == date)
        observed = exposure_regular & (exposure_dates == date)
        count = int(observed.sum())
        daily_minutes = exposure_minutes[observed] - 555
        call, put = (int(np.sum(rows & (events == side))) for side in (0, 1))
        records.append(dict(trading_date=date, observed_regular_candles=count,
            complete_regular_session=count == 375, first_observed_minute=int(daily_minutes.min()),
            last_observed_minute=int(daily_minutes.max()), missing_regular_minutes=375-count,
            raw_qualified_prediction_bars=int(np.sum(rows & (raw != 2))),
            post_policy_prediction_bars=int(np.sum(rows & (prediction != 2))),
            CALL=call, PUT=put, actionable_events=call+put))
    values = np.array([row['actionable_events'] for row in records], dtype=int)
    categories = dict(zero=int(np.sum(values == 0)), one=int(np.sum(values == 1)),
        two_to_three=int(np.sum((values >= 2) & (values <= 3))), more_than_three=int(np.sum(values > 3)))
    side_counts = lambda array: {name:int(np.sum(regular & (array == side))) for side,name in enumerate(('CALL','PUT'))}
    return dict(observed_regular_sessions=len(days), complete_regular_sessions=sum(row['complete_regular_session'] for row in records),
        partial_regular_sessions=sum(not row['complete_regular_session'] for row in records),
        raw_qualified_prediction_bars=int(np.sum(regular & (raw != 2))), raw_qualified_signal_counts=side_counts(raw),
        post_policy_prediction_bars=int(np.sum(regular & (prediction != 2))), post_policy_signal_counts=side_counts(prediction),
        actionable_event_count=int(np.sum(events != 2)), actionable_signal_counts=side_counts(events),
        overlap_suppressed_prediction_bars=int(np.sum(regular & (prediction != 2) & (events == 2))),
        excluded_nonregular_or_muhurat_prediction_bars=int(np.sum(~regular & (prediction != 2))),
        mean_events_per_session=float(values.mean()) if len(values) else None,
        median_events_per_session=float(np.median(values)) if len(values) else None,
        minimum_events_per_session=int(values.min()) if len(values) else None,
        maximum_events_per_session=int(values.max()) if len(values) else None,
        event_count_distribution={str(v):int(np.sum(values == v)) for v in np.unique(values)},
        session_categories=categories, session_percentages={k:100*v/len(days) if days else None for k,v in categories.items()},
        average_two_to_three_objective_met=bool(len(values) and 2 <= values.mean() <= 3), daily=records)


def independent_policy(move,call,positions,sessions,policy,context):
    """Rebuild static predicates and sequential state, without production policy."""
    move,call,positions,sessions=map(np.asarray,(move,call,positions,sessions))
    if policy['direction_source']!='price_action':
        raise ValueError('Fixed study requires observed causal event direction')
    side=context.price_action_side.to_numpy(int)
    strength=context.price_action_strength.to_numpy(float)
    if any(value.shape!=move.shape for value in (call,positions,sessions,side,strength)):
        raise ValueError('Policy inputs must align')
    sign=np.where(side==0,1.,-1.)
    gates={'stage1_move':move>=policy['move_threshold'],
           'direction_margin':abs(2*call-1)+1e-12>=policy['minimum_direction_margin'],
           'direction_confidence':np.where(side==0,call>=policy['call_threshold'],1-call>=policy['put_threshold']),
           'price_action_trigger':side!=2,'minimum_price_strength':strength>=policy['minimum_price_strength']}
    if policy['maximum_price_strength'] is not None:
        gates['maximum_price_strength']=strength<=policy['maximum_price_strength']
    if policy['require_trend_alignment']:
        gates['trend_alignment']=(sign*context.ema_3_vs_8.to_numpy()>0)&(sign*context.return_3m.to_numpy()>0)
    if policy['require_structural_alignment']:
        vals=context[['structural_trend_15m','structural_vwap_15m','structural_vwap_slope_15m']].to_numpy(float)
        gates['structural_alignment']=np.isfinite(vals).all(axis=1)&(vals*sign[:,None]>0).all(axis=1)
    minute=context.session_minute.to_numpy(float)+1
    allowed=np.isfinite(minute)&(minute>0)&(minute<360)&~((minute>=120)&(minute<255))
    if policy['block_chop_windows']:
        gates['session_window']=allowed
    if policy['require_setup_event']:
        names=['price_action_side','price_action_strength','structural_trend_5m','structural_trend_15m',
               'structural_vwap_15m','structural_vwap_slope_15m','session_minute']
        components={'finite_context':np.isfinite(context[names].to_numpy(float)).all(axis=1),
                    'directional_trigger':np.isin(side,[0,1]),'minimum_strength':strength>=policy['minimum_price_strength']}
        if policy['maximum_price_strength'] is not None:
            components['maximum_strength']=strength<=policy['maximum_price_strength']
        for name in names[2:-1]:
            components[name]=sign*context[name].to_numpy(float)>0
        components['session_window']=allowed
        for name,bound in [('vwap_atr',policy['max_extension_from_vwap_atr']),('candle_streak_signed',policy['max_consecutive_bars'])]:
            if bound is not None:
                values=context[name].to_numpy(float)
                components[name+'_within_bound']=np.isfinite(values)&(abs(values)<=bound)
        gates.update({'setup.'+name:values for name,values in components.items()})
        gates['structural_setup']=np.logical_and.reduce(list(components.values()))
    qualified=np.logical_and.reduce(list(gates.values()))
    raw=np.where(qualified,side,2).astype(np.int8)
    decision=np.full(len(move),2,dtype=np.int8)
    confirmed=np.zeros(len(move),bool)
    passed=np.zeros(len(move),bool)
    previous_qualified=-2;streak=0;last_session=None;last_position=None;last_side=None
    for i in np.flatnonzero(qualified):
        if i==previous_qualified+1 and i>0 and sessions[i]==sessions[i-1] and positions[i]==positions[i-1]+1 and side[i]==side[i-1]:
            streak+=1
        else:
            streak=1
        previous_qualified=i
        if streak<policy['confirmation_bars']:
            continue
        confirmed[i]=True
        cooldown=policy['cooldown_bars']
        if last_side is not None and last_side!=side[i] and policy['reversal_cooldown_bars'] is not None:
            cooldown=policy['reversal_cooldown_bars']
        if last_session==sessions[i] and last_position is not None and positions[i]-last_position<cooldown:
            continue
        decision[i]=side[i];passed[i]=True
        last_session,last_position,last_side=sessions[i],positions[i],side[i]
    funnel=[dict(gate='input',remaining=len(move),removed=0)]
    remaining=np.ones(len(move),bool)
    for name,values in gates.items():
        before=int(remaining.sum());remaining &= values
        funnel.append(dict(gate=name,remaining=int(remaining.sum()),removed=before-int(remaining.sum())))
    before=int(remaining.sum())
    for name,values in [('confirmation',confirmed),('cooldown',passed)]:
        count=int(values.sum());funnel.append(dict(gate=name,remaining=count,removed=before-count));before=count
    return raw,decision,dict(gate_masks=gates,confirmation=confirmed,cooldown=passed,ordered_funnel=funnel)


def independent_calibration(scores,target,timestamps,stage, *, refit_on_audit=True):
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import brier_score_loss,log_loss,balanced_accuracy_score
    scores,target=np.asarray(scores,float),np.asarray(target,int)
    times=pd.DatetimeIndex(pd.to_datetime(timestamps,utc=True))
    year=int(times.tz_convert('Asia/Kolkata').year[0])
    if year>=2026 or np.any(times.tz_convert('Asia/Kolkata').year!=year) or np.any(times.tz_convert('Asia/Kolkata').month>6):
        raise AssertionError('Invalid calibration period')
    boundary=pd.Timestamp(f'{year}-04-01',tz='Asia/Kolkata')
    end=pd.Timestamp(f'{year}-07-01',tz='Asia/Kolkata')
    if np.any(times+pd.Timedelta(minutes=30)>=end):
        raise AssertionError('Calibration crosses selection boundary')
    fit=np.asarray(times+pd.Timedelta(minutes=30)<boundary);audit=np.asarray(times>=boundary)
    info=dict(method='identity',rows=len(times),mapping_fit_rows=int(fit.sum()),audit_rows=int(audit.sum()),
              audit_start=boundary.isoformat(),purge_minutes=30,first_timestamp=times[0].isoformat(),last_timestamp=times[-1].isoformat())
    if min(fit.sum(),audit.sum())<100 or any(len(np.unique(target[m]))!=2 for m in (fit,audit)):
        return info
    clipped=np.clip(scores,1e-7,1-1e-7);logits=np.log(clipped/(1-clipped))
    if stage=='stage2':
        def offset(mask):
            low,high=-50.,50.
            for _ in range(120):
                value=(low+high)/2
                probability=1/(1+np.exp(-np.clip(logits[mask]+value,-50,50)))
                mean=(probability[target[mask]==0].mean()+probability[target[mask]==1].mean())/2
                if mean<.5:low=value
                else:high=value
            return (low+high)/2
        intercept=offset(fit);mapped=1/(1+np.exp(-np.clip(logits[audit]+intercept,-50,50)))
        counts=np.bincount(target[audit],minlength=2)
        weights=np.array([audit.sum()/(2*counts[y]) for y in target[audit]])
        info.update(method='balanced_logit_offset',slope=1.,intercept=offset(np.ones(len(scores),bool)) if refit_on_audit else intercept,mapping_intercept=intercept,
            raw_brier=float(brier_score_loss(target[audit],scores[audit],sample_weight=weights)),
            mapped_brier=float(brier_score_loss(target[audit],mapped,sample_weight=weights)),
            raw_log_loss=float(log_loss(target[audit],scores[audit],sample_weight=weights)),
            mapped_log_loss=float(log_loss(target[audit],mapped,sample_weight=weights)))
    else:
        estimator=LogisticRegression(C=1.,solver='lbfgs').fit(logits[fit,None],target[fit])
        mapped=estimator.predict_proba(logits[audit,None])[:,1]
        raw_ba=float(balanced_accuracy_score(target[audit],scores[audit]>=.5))
        mapped_ba=float(balanced_accuracy_score(target[audit],mapped>=.5))
        info.update(raw_brier=float(brier_score_loss(target[audit],scores[audit])),mapped_brier=float(brier_score_loss(target[audit],mapped)),
            raw_log_loss=float(log_loss(target[audit],scores[audit])),mapped_log_loss=float(log_loss(target[audit],mapped)),
            raw_balanced_accuracy=raw_ba,mapped_balanced_accuracy=mapped_ba)
        if estimator.coef_[0,0]>0 and info['mapped_brier']<info['raw_brier'] and info['mapped_log_loss']<info['raw_log_loss'] and mapped_ba>=raw_ba and mapped_ba>.5:
            if refit_on_audit:
                estimator.fit(logits[:,None],target)
            if estimator.coef_[0,0]>0:
                info.update(method='sigmoid',slope=float(estimator.coef_[0,0]),intercept=float(estimator.intercept_[0]))
    return info


def interval(success,count):
    from statistics import NormalDist
    if not count:return None
    z=NormalDist().inv_cdf(.975);p=success/count;denominator=1+z*z/count
    center=(p+z*z/(2*count))/denominator
    radius=z*np.sqrt(p*(1-p)/count+z*z/(4*count*count))/denominator
    return [float(max(0,center-radius)),float(min(1,center+radius))]


def independent_opportunities(frame,sessions,positions,labels,event_pred,candidate_side,trace):
    """Scalar frozen large-event construction, unique matching, and veto ledger."""
    times,nanos,dates,_=independent_clock(frame.timestamp)
    positions=np.asarray(positions);session=np.asarray(sessions);included=set(map(int,positions))
    local_index={int(position):i for i,position in enumerate(positions)}
    close=frame.close.to_numpy(float);atr=frame.atr_pct.to_numpy(float)
    known=positions[np.asarray(labels)>=0]
    gates=dict(trace['gate_masks'])
    gates.update(candidate_event=np.asarray(candidate_side)!=2,confirmation=trace['confirmation'],
                 cooldown=trace['cooldown'],actionable_episode=np.asarray(event_pred)!=2)
    gate_order=['population.base_available','population.options_available','population.clock_allowed',
        'population.event_trigger','population.setup_allowed','candidate_event','desired_direction','setup.finite_context','setup.directional_trigger',
        'setup.minimum_strength','setup.maximum_strength','setup.structural_trend_5m','setup.structural_trend_15m',
        'setup.structural_vwap_15m','setup.structural_vwap_slope_15m','setup.session_window','setup.vwap_atr_within_bound',
        'setup.candle_streak_signed_within_bound','structural_setup','price_action_trigger','minimum_price_strength',
        'maximum_price_strength','trend_alignment','structural_alignment','session_window','stage1_move',
        'direction_margin','direction_confidence','confirmation','cooldown','actionable_episode','one_to_one_matching']
    gate_order=[key for key in gate_order if key in gates or key in ('desired_direction','one_to_one_matching')]
    if set(gates)-set(gate_order):raise AssertionError('Unverified opportunity gate')
    breaks=np.r_[True,(np.diff(nanos)!=60_000_000_000)|(session[1:]!=session[:-1])|(dates[1:]!=dates[:-1])]
    segment=np.cumsum(breaks)
    available_counts=dict.fromkeys(gate_order,0);cumulative=dict.fromkeys(gate_order,0)
    failures={'no_eligible_early_window':0,**dict.fromkeys(gate_order,0)}
    used=set();records=[];blocked=-1
    for anchor in tqdm(known,desc='Verify opportunities',disable=len(known)<10000,leave=False):
        anchor=int(anchor);end=anchor+30
        if anchor<=blocked or end>=len(frame) or segment[anchor]!=segment[end]:continue
        if not all(i in included for i in range(anchor,end+1)):continue
        if not np.isfinite(atr[anchor]) or atr[anchor]<=0 or not np.isfinite(close[anchor:end+1]).all() or min(close[anchor:end+1])<=0:continue
        barrier=max(.0015,3*atr[anchor]);hit=None
        for i in range(anchor+1,end+1):
            change=close[i]/close[anchor]-1
            if abs(change)>=barrier:
                hit=i;direction=0 if change>=barrier else 1;break
        if hit is None:continue
        blocked=end;sign=1 if direction==0 else -1
        eligible=[];room={}
        for p in range(max(anchor-5,hit-24,0),hit):
            if p not in local_index or segment[p]!=segment[anchor]:continue
            remaining=1-sign*(close[p]/close[anchor]-1)/barrier
            if np.isfinite(remaining) and remaining>=.5-1e-12:
                eligible.append(p);room[p]=remaining
        active=set(eligible);first=None if active else 'no_eligible_early_window'
        for key in gate_order:
            if key=='desired_direction':passed={p for p in eligible if candidate_side[local_index[p]]==direction}
            elif key=='one_to_one_matching':passed=set(eligible)-used
            else:passed={p for p in eligible if gates[key][local_index[p]]}
            available_counts[key]+=int(bool(passed));active &= passed;cumulative[key]+=int(bool(active))
            if first is None and not active:first=key
        matched=min(active) if active else None
        if matched is None:failures[first]+=1
        else:used.add(matched)
        overlap=any(candidate_side[local_index[p]]==direction and trace['cooldown'][local_index[p]]
                    and event_pred[local_index[p]]==2 for p in eligible)
        records.append(dict(anchor_position=anchor,hit_position=hit,end_position=end,direction=direction,
            threshold_return=float(barrier),anchor_timestamp=times[anchor].isoformat(),
            decision_as_of=(times[anchor]+pd.Timedelta(minutes=1)).isoformat(),hit_timestamp=times[hit].isoformat(),
            hit_as_of=(times[hit]+pd.Timedelta(minutes=1)).isoformat(),observed_move_return=float(change),
            time_to_hit_minutes=hit-anchor,trading_date=dates[anchor],captured=matched is not None,
            matched_signal_position=matched,remaining_target_fraction=float(room[matched]) if matched is not None else None,
            first_failed_gate=first,overlapping_post_policy_candidate=bool(overlap)))
    count=len(records);captured=len(used);sides={}
    for side,name in enumerate(('CALL','PUT')):
        population=[r for r in records if r['direction']==side];hits=sum(r['captured'] for r in population)
        sides[name]=dict(opportunities=len(population),captured=hits,missed=len(population)-hits,
            capture_rate=hits/len(population) if population else None,capture_wilson_95=interval(hits,len(population)))
    return dict(config=dict(horizon=30,minimum_move=.0015,atr_multiple=3.,signal_lookback=5),
        opportunity_count=count,captured=captured,missed=count-captured,capture_rate=captured/count if count else None,
        missed_rate=(count-captured)/count if count else None,capture_wilson_95=interval(captured,count),per_side=sides,
        gate_order=gate_order,independent_gate_availability=available_counts,cumulative_gate_availability=cumulative,
        first_failed_gate_counts=failures,overlapping_post_policy_opportunities=sum(r['overlapping_post_policy_candidate'] for r in records),events=records)


def raw_context(frame, options, available, raw_cusum):
    from entry_ai.features.classification import MODEL_INPUT_FEATURES
    from entry_ai.verify_classification_run import independent_setup_relative_features
    """No pre-model spacing: keep every available causal raw trigger."""
    _,_,_,minute=independent_clock(frame.timestamp)
    context=frame.copy()
    context['price_action_side']=np.asarray(raw_cusum)
    context['price_action_strength']=np.where(np.asarray(raw_cusum)!=2,1.,0.)
    relative=independent_setup_relative_features(context)
    native=(np.asarray(raw_cusum)!=2)&np.asarray(available)&np.isfinite(relative.to_numpy(float)).all(axis=1)
    population={'base_available':np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1),
        'options_available':options.option_context_available.to_numpy(bool),
        'clock_allowed':(minute>=570)&(minute<=899),
        'event_trigger':np.isin(raw_cusum,[0,1]),'setup_allowed':np.ones(len(frame),bool)}
    context.loc[~native,'price_action_side']=2
    return context,relative,native,population

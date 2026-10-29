"""Causal event starts and supervised expansion diagnostics, research only."""
import numpy as np
import pandas as pd

from entry_ai.evaluation.actionable import regular_session_mask, deduplicate_actionable_events


def cusum_events(frame, threshold=2.5, horizon=24):
    """Symmetric cumulative close return in prior-ATR units, reset at gaps/dates.

    Event direction is known at the closed candle. Fixed-horizon spacing is
    applied BEFORE any outcome or score, so fitting and inference see the same
    event population. No event is forced to satisfy a daily count.
    """
    if threshold != 2.5 or horizon != 24:
        raise ValueError('CUSUM geometry is fixed by this study')
    times = pd.DatetimeIndex(pd.to_datetime(frame.timestamp, utc=True))
    regular = regular_session_mask(times)
    dates = times.tz_convert('Asia/Kolkata').strftime('%Y-%m-%d').to_numpy()
    nanos = times.as_unit('ns').asi8
    close, atr = frame.close.to_numpy(float), frame.atr_pct.to_numpy(float)
    raw = np.full(len(frame), 2, dtype=np.int8)
    positive = negative = 0.
    for i in range(1, len(frame)):
        if (dates[i] != dates[i-1] or nanos[i]-nanos[i-1] != 60_000_000_000
                or not regular[i] or not regular[i-1]
                or not np.isfinite([close[i], close[i-1], atr[i-1]]).all()
                or min(close[i], close[i-1], atr[i-1]) <= 0):
            positive = negative = 0.
            continue
        change = (close[i]/close[i-1]-1)/atr[i-1]
        positive, negative = max(0., positive+change), min(0., negative+change)
        if positive >= threshold or negative <= -threshold:
            raw[i] = 0 if positive >= threshold else 1
            positive = negative = 0.
    spaced, _ = deduplicate_actionable_events(times, raw, horizon_bars=horizon)
    return raw, spaced


def expansion_labels(frame, sessions, horizon=30):
    """Auxiliary large-MOVE target; NEVER replaces primary CALL/PUT labels."""
    times = pd.to_datetime(frame.timestamp, utc=True)
    regular = regular_session_mask(times)
    groups = np.asarray(sessions)
    close, atr = frame.close.to_numpy(float), frame.atr_pct.to_numpy(float)
    size = len(frame)
    positions = np.arange(size)
    right = positions + horizon
    valid = right < size
    ii = positions[valid]
    valid[ii] &= (groups[ii] == groups[right[ii]]) & regular[ii] & regular[right[ii]]
    valid[ii] &= (times.iloc[right[ii]].to_numpy()-times.iloc[ii].to_numpy()) == pd.Timedelta(minutes=horizon)
    valid &= np.isfinite(close) & (close > 0) & np.isfinite(atr) & (atr > 0)
    result = np.full(size, -1, dtype=np.int8)
    result[valid] = 0
    ii = positions[valid]
    magnitude = np.maximum(.0015, 3*atr[ii])
    for offset in range(1, horizon+1):
        future = close[ii+offset]
        finite = np.isfinite(future) & (future > 0)
        result[ii[~finite]] = -1
        hit = finite & (np.abs(future/close[ii]-1) >= magnitude) & (result[ii] >= 0)
        result[ii[hit]] = 1
    return result


def label_quality(frame, sessions, positions, primary, horizon=24):
    """Retrospective train-only close/HL ambiguity audit, no target substitution."""
    close = frame.close.to_numpy(float)
    high, low, atr = (frame[name].to_numpy(float) for name in ('high','low','atr_pct'))
    rows = []
    for i in positions:
        if primary[i] < 0 or i+horizon >= len(frame) or sessions.iloc[i] != sessions.iloc[i+horizon]:
            continue
        threshold = max(.0004, atr[i])
        future = close[i+1:i+horizon+1]/close[i]-1
        up = np.flatnonzero(future >= threshold)
        down = np.flatnonzero(future <= -threshold)
        hit = min(up[0] if len(up) else horizon, down[0] if len(down) else horizon)
        hi = np.flatnonzero(high[i+1:i+horizon+1]/close[i]-1 >= threshold)
        lo = np.flatnonzero(low[i+1:i+horizon+1]/close[i]-1 <= -threshold)
        h0, l0 = hi[0] if len(hi) else horizon, lo[0] if len(lo) else horizon
        rows.append((hit+1 if hit<horizon else None, bool(len(up) and len(down)),
                     h0==l0 and h0<horizon, (0 if h0<l0 else 1 if l0<h0 else 2)))
    resolved = [r[0] for r in rows if r[0] is not None]
    return {'rows':len(rows),'median_close_first_passage_bars':float(np.median(resolved)) if resolved else None,
        'both_close_barriers_within_horizon':sum(r[1] for r in rows),
        'same_first_intrabar_two_sided_ambiguous':sum(r[2] for r in rows),
        'scope':'Training rows only. High/low dual-hit order is unknowable from OHLC; no alternative labels used for ranking.'}

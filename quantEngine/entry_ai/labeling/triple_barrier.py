import pandas as pd
import numpy as np

from config.settings import get_settings
from entry_ai.event_resolution import (
    resolve_first_successful_directional_event, 
    resolve_dynamic_barrier_trade, 
    TradeOutcome
)
from entry_ai.labeling.label_config import LABEL_MAP, LABEL_MAP_INVERSE

def generate_triple_barrier_labels(
    df: pd.DataFrame, 
    session_ids: pd.Series, 
    volatility_series: pd.Series,
    target_multiplier: float = None, 
    stop_multiplier: float = None, 
    lookahead_candles: int = None
) -> pd.DataFrame:
    """
    Generates deterministic, session-aware labels using volatility-scaled barriers (V2).
    """
    if not df.index.equals(session_ids.index):
        raise ValueError("df and session_ids indexes must match exactly")
    if not df.index.equals(volatility_series.index):
        raise ValueError("df and volatility_series indexes must match exactly")

    settings = get_settings()
    target_multiplier = target_multiplier if target_multiplier is not None else settings.tb_target_multiplier
    stop_multiplier = stop_multiplier if stop_multiplier is not None else settings.tb_stop_multiplier
    lookahead_candles = lookahead_candles if lookahead_candles is not None else settings.lookahead_candles

    if target_multiplier <= 0 or not np.isfinite(target_multiplier):
        raise ValueError(f"Invalid target_multiplier: {target_multiplier}")
    if stop_multiplier <= 0 or not np.isfinite(stop_multiplier):
        raise ValueError(f"Invalid stop_multiplier: {stop_multiplier}")
    if not isinstance(lookahead_candles, int) or lookahead_candles <= 0:
        raise ValueError(f"Invalid lookahead_candles: {lookahead_candles}")

    n = len(df)
    
    timestamps = df['timestamp'].values
    opens = df['open'].values
    highs = df['high'].values
    lows = df['low'].values
    closes = df['close'].values
    sessions = session_ids.values
    vols = volatility_series.values
    
    out_signal_ts = []
    out_entry_ts = []
    out_entry_price = []
    out_volatility = []
    out_target_call = []
    out_stop_call = []
    out_target_put = []
    out_stop_put = []
    out_call_outcome = []
    out_put_outcome = []
    out_event_offset = []
    out_event_ts = []
    out_event_price = []
    out_event_type = []
    out_eval_window_end_ts = []
    out_eval_window_end_price = []
    out_label = []
    out_label_name = []

    def append_nan(signal_time):
        out_label.append(np.nan)
        out_label_name.append(np.nan)
        out_signal_ts.append(signal_time)
        out_entry_ts.append(pd.NaT)
        out_entry_price.append(np.nan)
        out_volatility.append(np.nan)
        out_target_call.append(np.nan)
        out_stop_call.append(np.nan)
        out_target_put.append(np.nan)
        out_stop_put.append(np.nan)
        out_call_outcome.append(np.nan)
        out_put_outcome.append(np.nan)
        out_event_offset.append(np.nan)
        out_event_ts.append(pd.NaT)
        out_event_price.append(np.nan)
        out_event_type.append(np.nan)
        out_eval_window_end_ts.append(pd.NaT)
        out_eval_window_end_price.append(np.nan)

    for i in range(n):
        signal_ts = timestamps[i]
        
        if i + 1 >= n or sessions[i] != sessions[i+1]:
            append_nan(signal_ts)
            continue
            
        vol = vols[i]
        if pd.isna(vol) or not np.isfinite(vol) or vol <= 0:
            append_nan(signal_ts)
            continue
            
        entry_price = opens[i+1]
        entry_ts = timestamps[i+1]
        
        if pd.isna(entry_price) or not np.isfinite(entry_price) or entry_price <= 0:
            append_nan(signal_ts)
            continue
        
        target_dist = vol * target_multiplier
        stop_dist = vol * stop_multiplier
        
        target_price_call = entry_price * (1 + target_dist)
        stop_price_call = entry_price * (1 - stop_dist)
        target_price_put = entry_price * (1 - target_dist)
        stop_price_put = entry_price * (1 + stop_dist)
        
        if (not np.isfinite(target_price_call) or not np.isfinite(stop_price_call) or 
            not np.isfinite(target_price_put) or not np.isfinite(stop_price_put) or
            target_price_call <= entry_price or stop_price_call >= entry_price or stop_price_call <= 0 or
            target_price_put >= entry_price or stop_price_put <= entry_price):
            append_nan(signal_ts)
            continue
        
        future_highs = []
        future_lows = []
        future_closes = []
        last_eval_idx = i
        
        invalid_ohlc = False
        for j in range(1, lookahead_candles + 1):
            target_idx = i + j
            if target_idx >= n:
                break
            if sessions[target_idx] != sessions[i]:
                break
                
            h = highs[target_idx]
            l = lows[target_idx]
            c = closes[target_idx]
            o = opens[target_idx]
            
            if not (np.isfinite(h) and np.isfinite(l) and np.isfinite(c) and np.isfinite(o) and h >= l):
                invalid_ohlc = True
                break
                
            future_highs.append(h)
            future_lows.append(l)
            future_closes.append(c)
            last_eval_idx = target_idx
            
        if invalid_ohlc or len(future_highs) == 0:
            append_nan(signal_ts)
            continue
            
        future_highs = np.array(future_highs)
        future_lows = np.array(future_lows)
        future_closes = np.array(future_closes)
        
        call_result = resolve_dynamic_barrier_trade(
            direction="CALL",
            entry_price=entry_price,
            target_price=target_price_call,
            stop_price=stop_price_call,
            future_highs=future_highs,
            future_lows=future_lows,
            future_closes=future_closes
        )
        
        put_result = resolve_dynamic_barrier_trade(
            direction="PUT",
            entry_price=entry_price,
            target_price=target_price_put,
            stop_price=stop_price_put,
            future_highs=future_highs,
            future_lows=future_lows,
            future_closes=future_closes
        )
        
        first_event = resolve_first_successful_directional_event(
            call_result=call_result,
            put_result=put_result,
            call_target=target_price_call,
            put_target=target_price_put
        )
        
        if first_event.outcome == TradeOutcome.TARGET_HIT and first_event.direction in ["CALL", "PUT"]:
            lbl = LABEL_MAP[first_event.direction]
        else:
            lbl = LABEL_MAP['NO_TRADE']
                    
        event_ts = timestamps[i + 1 + first_event.event_offset] if first_event.event_offset is not None else pd.NaT
        event_off = first_event.event_offset if first_event.event_offset is not None else np.nan
        
        out_label.append(lbl)
        out_label_name.append(LABEL_MAP_INVERSE[lbl])
        out_signal_ts.append(signal_ts)
        out_entry_ts.append(entry_ts)
        out_entry_price.append(entry_price)
        out_volatility.append(vol)
        out_target_call.append(target_price_call)
        out_stop_call.append(stop_price_call)
        out_target_put.append(target_price_put)
        out_stop_put.append(stop_price_put)
        out_call_outcome.append(call_result.outcome.value)
        out_put_outcome.append(put_result.outcome.value)
        out_event_offset.append(event_off)
        out_event_ts.append(event_ts)
        out_event_price.append(first_event.event_price if first_event.event_price is not None else np.nan)
        out_event_type.append(first_event.outcome.value if first_event.outcome is not None else np.nan)
        out_eval_window_end_ts.append(timestamps[last_eval_idx])
        out_eval_window_end_price.append(closes[last_eval_idx])
        
    out_df = pd.DataFrame({
        'signal_timestamp': df['timestamp'],
        'entry_timestamp': out_entry_ts,
        'entry_price': out_entry_price,
        'volatility_at_signal': out_volatility,
        'target_price_call': out_target_call,
        'stop_price_call': out_stop_call,
        'target_price_put': out_target_put,
        'stop_price_put': out_stop_put,
        'call_outcome': out_call_outcome,
        'put_outcome': out_put_outcome,
        'event_offset': out_event_offset,
        'event_timestamp': out_event_ts,
        'event_price': out_event_price,
        'event_type': out_event_type,
        'evaluation_window_end_timestamp': out_eval_window_end_ts,
        'evaluation_window_end_price': out_eval_window_end_price,
        'evaluation_end_timestamp': out_eval_window_end_ts,  # Backward compatibility
        'evaluation_end_price': out_eval_window_end_price,   # Backward compatibility
        'label': out_label,
        'label_name': out_label_name
    }, index=df.index)
    
    return out_df

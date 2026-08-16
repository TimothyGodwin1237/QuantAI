import pandas as pd
import numpy as np

from config.settings import get_settings
from entry_ai.event_resolution import resolve_dynamic_barrier_trade, TradeOutcome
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
    settings = get_settings()
    target_multiplier = target_multiplier if target_multiplier is not None else settings.tb_target_multiplier
    stop_multiplier = stop_multiplier if stop_multiplier is not None else settings.tb_stop_multiplier
    lookahead_candles = lookahead_candles if lookahead_candles is not None else settings.lookahead_candles

    if target_multiplier <= 0 or not np.isfinite(target_multiplier):
        raise ValueError(f"Invalid target_multiplier: {target_multiplier}")
    if stop_multiplier <= 0 or not np.isfinite(stop_multiplier):
        raise ValueError(f"Invalid stop_multiplier: {stop_multiplier}")
    if lookahead_candles <= 0:
        raise ValueError(f"Invalid lookahead_candles: {lookahead_candles}")

    n = len(df)
    
    # Pre-extract arrays for faster iteration
    timestamps = df['timestamp'].values
    opens = df['open'].values
    highs = df['high'].values
    lows = df['low'].values
    closes = df['close'].values
    sessions = session_ids.values
    vols = volatility_series.values
    
    # Pre-allocate lists for standard output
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
        
        # Step 1: Check if T+1 exists
        if i + 1 >= n or sessions[i] != sessions[i+1]:
            append_nan(signal_ts)
            continue
            
        # Step 2: Validate Volatility
        vol = vols[i]
        if pd.isna(vol) or not np.isfinite(vol) or vol <= 0:
            append_nan(signal_ts)
            continue
            
        # Step 3: entry_price = open[T+1]
        entry_price = opens[i+1]
        entry_ts = timestamps[i+1]
        
        if pd.isna(entry_price) or not np.isfinite(entry_price) or entry_price <= 0:
            append_nan(signal_ts)
            continue
        
        # Calculate dynamic barriers
        target_dist = vol * target_multiplier
        stop_dist = vol * stop_multiplier
        
        target_price_call = entry_price * (1 + target_dist)
        stop_price_call = entry_price * (1 - stop_dist)
        target_price_put = entry_price * (1 - target_dist)
        stop_price_put = entry_price * (1 + stop_dist)
        
        # Validate barrier prices
        if (not np.isfinite(target_price_call) or not np.isfinite(stop_price_call) or 
            not np.isfinite(target_price_put) or not np.isfinite(stop_price_put) or
            target_price_call <= entry_price or stop_price_call >= entry_price or stop_price_call <= 0 or
            target_price_put >= entry_price or stop_price_put <= entry_price):
            append_nan(signal_ts)
            continue
        
        # Step 4: Build the future window
        future_highs = []
        future_lows = []
        future_closes = []
        last_eval_idx = i
        
        for j in range(1, lookahead_candles + 1):
            target_idx = i + j
            if target_idx >= n:
                break
            if sessions[target_idx] != sessions[i]:
                break
                
            future_highs.append(highs[target_idx])
            future_lows.append(lows[target_idx])
            future_closes.append(closes[target_idx])
            last_eval_idx = target_idx
            
        future_highs = np.array(future_highs)
        future_lows = np.array(future_lows)
        future_closes = np.array(future_closes)
        
        if len(future_highs) == 0:
            append_nan(signal_ts)
            continue
            
        # Step 5: Evaluate CALL
        call_result = resolve_dynamic_barrier_trade(
            direction="CALL",
            entry_price=entry_price,
            target_price=target_price_call,
            stop_price=stop_price_call,
            future_highs=future_highs,
            future_lows=future_lows,
            future_closes=future_closes
        )
        
        # Step 6: Evaluate PUT
        put_result = resolve_dynamic_barrier_trade(
            direction="PUT",
            entry_price=entry_price,
            target_price=target_price_put,
            stop_price=stop_price_put,
            future_highs=future_highs,
            future_lows=future_lows,
            future_closes=future_closes
        )
        
        # Step 7: Resolve label based on FIRST event
        call_offset = call_result.event_offset if call_result.event_offset is not None else float('inf')
        put_offset = put_result.event_offset if put_result.event_offset is not None else float('inf')
        
        if call_offset < put_offset:
            winning_res = call_result
            winning_dir = "CALL"
        elif put_offset < call_offset:
            winning_res = put_result
            winning_dir = "PUT"
        else:
            # same offset
            if call_result.outcome == TradeOutcome.TARGET_HIT and put_result.outcome != TradeOutcome.TARGET_HIT:
                winning_res = call_result
                winning_dir = "CALL"
            elif put_result.outcome == TradeOutcome.TARGET_HIT and call_result.outcome != TradeOutcome.TARGET_HIT:
                winning_res = put_result
                winning_dir = "PUT"
            else:
                # Both STOPPED, both TIMEOUT, or both TARGET_HIT
                winning_res = call_result
                winning_dir = "NONE"
                
        if winning_res.outcome == TradeOutcome.TARGET_HIT and winning_dir != "NONE":
            lbl = LABEL_MAP[winning_dir]
        else:
            lbl = LABEL_MAP['NO_TRADE']
                    
        event_ts = timestamps[i + 1 + winning_res.event_offset] if winning_res.event_offset is not None else pd.NaT
        event_off = winning_res.event_offset if winning_res.event_offset is not None else np.nan
        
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
        out_event_price.append(winning_res.event_price if winning_res.event_price is not None else np.nan)
        out_event_type.append(winning_res.outcome.value if winning_res.outcome is not None else np.nan)
        out_eval_window_end_ts.append(timestamps[last_eval_idx])
        out_eval_window_end_price.append(closes[last_eval_idx])
        
    out_df = pd.DataFrame({
        'signal_timestamp': out_signal_ts,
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

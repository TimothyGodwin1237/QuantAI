import pandas as pd
import numpy as np
from datetime import datetime
from typing import Tuple

from entry_ai.data.data_quality import TrainingDataQualityReport

def filter_training_data(
    df: pd.DataFrame,
    *,
    include_muhurat: bool = False,
    session_start: str = "09:15",
    session_end: str = "15:30",
    session_timezone: str = "Asia/Kolkata"
) -> Tuple[pd.DataFrame, TrainingDataQualityReport]:
    """
    Applies deterministic eligibility rules to the raw historical data.
    Does not mutate the input DataFrame.
    
    Timestamp Contract:
    - Input/output timestamps remain unchanged (e.g., UTC).
    - Session eligibility is evaluated strictly in the configured session_timezone.
    - Naive timestamps are interpreted as UTC for eligibility calculations.
    - The raw input DataFrame is never mutated.
    
    Uniqueness Contract:
    - For a single-symbol dataset, the combination of (symbol, token, interval, timestamp)
      must be unique when those columns exist.
    """
    raw_rows = len(df)
    
    req_cols = ['timestamp', 'open', 'high', 'low', 'close']
    missing = [c for c in req_cols if c not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns in dataset: {missing}")
        
    ohlc_cols = ['open', 'high', 'low', 'close']
    for col in ohlc_cols:
        if not pd.api.types.is_numeric_dtype(df[col]):
            raise ValueError(f"{col} column must be numeric")

    if not pd.api.types.is_datetime64_any_dtype(df['timestamp']):
        raise ValueError("timestamp column must be of type datetime64")
    
    if raw_rows == 0:
        return df.copy(), TrainingDataQualityReport(
            raw_rows=0, eligible_rows=0, excluded_rows=0,
            excluded_outside_session=0, excluded_muhurat=0,
            excluded_invalid_ohlc=0, excluded_duplicates=0,
            trading_days=0, eligible_trading_days=0, missing_interval_count=0
        )
        
    # 1. Structural duplicate checks
    # Duplicate resolution keeps the first occurrence in the supplied DataFrame.
    # Callers must provide deterministic ordering when duplicate resolution matters.
    dup_cols = []
    for col in ['symbol', 'token', 'interval', 'timestamp']:
        if col in df.columns:
            dup_cols.append(col)
            
    is_dup = df.duplicated(subset=dup_cols, keep='first') if dup_cols else pd.Series(False, index=df.index)
    excluded_duplicates = is_dup.sum()
    
    # 2. Invalid OHLC
    # Explicitly check for NaNs and Infinities, then verify structural boundaries
    invalid_ohlc = (
        df[['open', 'high', 'low', 'close']].isna().any(axis=1) |
        np.isinf(df[['open', 'high', 'low', 'close']]).any(axis=1) |
        (df['high'] < df['open']) |
        (df['high'] < df['close']) |
        (df['low'] > df['open']) |
        (df['low'] > df['close']) |
        (df['high'] < df['low'])
    )
    excluded_invalid_ohlc = invalid_ohlc.sum()
    
    # 3. Muhurat rule
    if 'is_muhurat' in df.columns and not include_muhurat:
        is_muh = df['is_muhurat'] == True
        excluded_muhurat = is_muh.sum()
    else:
        is_muh = pd.Series(False, index=df.index)
        excluded_muhurat = 0
        
    # 4. Outside session
    temp_ts = df['timestamp'].copy()
    if temp_ts.dt.tz is None:
        temp_ts = temp_ts.dt.tz_localize('UTC')
        
    local_time = temp_ts.dt.tz_convert(session_timezone).dt.time
    
    start_t = datetime.strptime(session_start, "%H:%M").time()
    end_t = datetime.strptime(session_end, "%H:%M").time()
    
    outside_session = (local_time < start_t) | (local_time > end_t)
    excluded_outside_session = outside_session.sum()
    
    # Combine invalid masks
    invalid_mask = is_dup | invalid_ohlc | is_muh | outside_session
    valid_mask = ~invalid_mask
    
    filtered_df = df[valid_mask].copy()
    
    # Ensure chronological order
    if not filtered_df['timestamp'].is_monotonic_increasing:
        filtered_df = filtered_df.sort_values('timestamp')
        
    # Gap and session detection
    if len(filtered_df) > 0:
        temp_filtered_ts = filtered_df['timestamp'].copy()
        if temp_filtered_ts.dt.tz is None:
            temp_filtered_ts = temp_filtered_ts.dt.tz_localize('UTC')
            
        local_dates = temp_filtered_ts.dt.tz_convert(session_timezone).dt.date
        unique_eligible_days = local_dates.nunique()
        
        missing_intervals = 0
        grouped = temp_filtered_ts.groupby(local_dates)
        for _, group in grouped:
            if len(group) <= 1:
                continue
            # Calculate gaps strictly intra-day using timestamps
            delta_minutes = group.diff().dt.total_seconds() / 60.0
            day_missing = ((delta_minutes > 1) * np.floor(delta_minutes - 1)).sum()
            missing_intervals += int(day_missing)
    else:
        unique_eligible_days = 0
        missing_intervals = 0
        
    raw_local_dates = temp_ts.dt.tz_convert(session_timezone).dt.date
    total_raw_days = raw_local_dates.nunique()
    
    report = TrainingDataQualityReport(
        raw_rows=raw_rows,
        eligible_rows=len(filtered_df),
        excluded_rows=raw_rows - len(filtered_df),
        excluded_outside_session=int(excluded_outside_session),
        excluded_muhurat=int(excluded_muhurat),
        excluded_invalid_ohlc=int(excluded_invalid_ohlc),
        excluded_duplicates=int(excluded_duplicates),
        trading_days=total_raw_days,
        eligible_trading_days=unique_eligible_days,
        missing_interval_count=missing_intervals
    )
    
    return filtered_df, report

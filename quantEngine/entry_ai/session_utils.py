import pandas as pd
from entry_ai.config.settings import get_settings

def assign_session_id(df: pd.DataFrame) -> pd.Series:
    """
    Assigns a deterministic session_id to each candle.
    A session is a contiguous sequence of trading candles.
    
    A new session starts after SESSION_GAP_MINUTES or a Muhurat flag change.
    
    This function sorts the data chronologically before calculating gaps.
    
    Args:
        df: DataFrame containing 'timestamp' (or DatetimeIndex).
        
    Returns:
        pd.Series of integer session IDs (int64) with the same index as the sorted data.
    """
    if len(df) == 0:
        return pd.Series(index=df.index, dtype="int64")

    # Sort data chronologically
    df_sorted = df.sort_index() if isinstance(df.index, pd.DatetimeIndex) else df.sort_values('timestamp')

    settings = get_settings()
    gap_threshold = pd.Timedelta(minutes=settings.session_gap_minutes)

    if isinstance(df_sorted.index, pd.DatetimeIndex):
        timestamps = df_sorted.index.to_series()
    else:
        timestamps = df_sorted['timestamp']

    # Calculate time differences between consecutive rows
    time_diffs = timestamps.diff()

    # Identify boundaries: Time gap exceeds threshold
    local_dates = pd.to_datetime(timestamps, utc=True).dt.tz_convert("Asia/Kolkata").dt.date
    gap_boundary = (time_diffs > gap_threshold) | local_dates.ne(local_dates.shift())
    if "is_muhurat" in df_sorted:
        gap_boundary |= df_sorted["is_muhurat"].ne(df_sorted["is_muhurat"].shift())
    
    # The first row is always the start of a session
    gap_boundary.iloc[0] = True

    # Cumulative sum creates a unique integer ID for each contiguous block (session)
    session_ids = gap_boundary.cumsum().astype("int64")
    
    # Realign with original index if necessary, though typical usage is already sorted
    return session_ids.loc[df.index]

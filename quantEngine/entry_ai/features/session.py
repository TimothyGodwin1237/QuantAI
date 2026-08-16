import pandas as pd

def add_session_features(df_out: pd.DataFrame, timestamps: pd.Series) -> None:
    """
    In-place extraction of session metadata and timezone-aware timestamps.
    Required inputs: 'session_progress_percent', 'is_muhurat'
    """
    df_out['session_progress_percent'] = df_out['session_progress_percent'].astype(float)
    df_out['is_muhurat'] = df_out['is_muhurat'].astype(float)
    
    if hasattr(timestamps, "dt"):
        df_out['hour_of_day'] = timestamps.dt.hour.astype(float)
        df_out['minute_of_hour'] = timestamps.dt.minute.astype(float)
    else:
        df_out['hour_of_day'] = timestamps.hour.astype(float)
        df_out['minute_of_hour'] = timestamps.minute.astype(float)

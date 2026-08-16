import pandas as pd
from config.settings import get_settings
from entry_ai.labeling.fixed_barrier import generate_fixed_barrier_labels
from entry_ai.labeling.triple_barrier import generate_triple_barrier_labels

def generate_entry_labels(
    df: pd.DataFrame,
    session_ids: pd.Series,
    volatility_series: pd.Series = None,
    labeling_method: str = None
) -> pd.DataFrame:
    """
    Facade for generating Entry AI labels based on configuration or explicit method.
    """
    if len(df) != len(session_ids):
        raise ValueError(f"Input alignment error: len(df)={len(df)}, len(session_ids)={len(session_ids)}")
        
    required_cols = {'timestamp', 'open', 'high', 'low', 'close'}
    missing = required_cols - set(df.columns)
    if missing:
        raise ValueError(f"Missing required columns in DataFrame: {missing}")

    settings = get_settings()
    method = labeling_method if labeling_method is not None else settings.labeling_method
    
    if method == "fixed":
        return generate_fixed_barrier_labels(
            df=df,
            session_ids=session_ids
        )
    elif method == "triple_barrier":
        if volatility_series is None:
            raise ValueError("volatility_series is required for triple_barrier labeling method")
            
        if len(df) != len(volatility_series):
            raise ValueError(f"Input alignment error: len(df)={len(df)}, len(volatility_series)={len(volatility_series)}")
            
        return generate_triple_barrier_labels(
            df=df,
            session_ids=session_ids,
            volatility_series=volatility_series
        )
    else:
        raise ValueError(f"Unsupported labeling method: {method}")

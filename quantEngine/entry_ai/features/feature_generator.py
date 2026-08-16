import pandas as pd

from .price import add_price_features
from .trend import add_trend_features
from .momentum import add_momentum_features
from .volatility import add_volatility_features
from .session import add_session_features
from .feature_config import FEATURE_NAMES

def generate_features(df: pd.DataFrame, session_ids: pd.Series) -> pd.DataFrame:
    """
    Coordinator to generate Entry AI features.
    
    Args:
        df: DataFrame containing at least 'timestamp', 'open', 'high', 'low', 'close', 
            'session_progress_percent', 'is_muhurat'.
        session_ids: Series of session IDs matching df.
        
    Returns:
        DataFrame containing original columns plus all feature columns in the designated order.
    """
    # 1. Validate required columns
    required_cols = ['timestamp', 'open', 'high', 'low', 'close', 'session_progress_percent', 'is_muhurat']
    for col in required_cols:
        if col not in df.columns and (col == 'timestamp' and df.index.name != 'timestamp'):
            raise ValueError(f"Missing required column: {col}")
            
    # 2. Ensure chronological ordering
    if isinstance(df.index, pd.DatetimeIndex):
        df_out = df.sort_index().copy()
        timestamps = df_out.index.tz_convert('Asia/Kolkata') if df_out.index.tz is not None else df_out.index.tz_localize('UTC').tz_convert('Asia/Kolkata')
    else:
        df_out = df.sort_values('timestamp').copy()
        # Convert timestamp column to datetime if not already
        df_out['timestamp'] = pd.to_datetime(df_out['timestamp'])
        if df_out['timestamp'].dt.tz is None:
            timestamps = df_out['timestamp'].dt.tz_localize('UTC').dt.tz_convert('Asia/Kolkata')
        else:
            timestamps = df_out['timestamp'].dt.tz_convert('Asia/Kolkata')
            
    session_ids = session_ids.loc[df_out.index]
    
    # 3. Call category-specific functions
    add_price_features(df_out, session_ids)
    add_trend_features(df_out, session_ids) # ADX is session-bound, MACD/SMA/EMA are cross-session
    add_momentum_features(df_out, session_ids) # RSI is session-bound
    add_volatility_features(df_out, session_ids) # ATR, Rolling Vol are session-bound. Bollinger needs SMA from trend
    add_session_features(df_out, timestamps)
    
    return df_out

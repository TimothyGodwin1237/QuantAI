from dataclasses import dataclass, field
from typing import Dict, Any

@dataclass(frozen=True)
class TrainingConfig:
    """
    Configuration for Entry AI Training Pipeline.
    """
    symbol: str = 'NIFTY'
    labeling_method: str = 'triple_barrier'
    
    train_ratio: float = 0.70
    validation_ratio: float = 0.15
    test_ratio: float = 0.15
    purge_candles: int = 15
    
    session_timezone: str = "Asia/Kolkata"
    session_start: str = "09:15"
    session_end: str = "15:30"
    include_muhurat: bool = False
    
    min_trade_rate: float = 0.01
    
    output_dir: str = 'artifacts/entry_ai'
    
    xgboost_params: Dict[str, Any] = field(default_factory=lambda: {
        'objective': 'multi:softprob',
        'num_class': 3,
        'learning_rate': 0.05,
        'max_depth': 4,
        'n_estimators': 200,
        'subsample': 0.8,
        'colsample_bytree': 0.8,
        'eval_metric': 'mlogloss',
        'random_state': 42
    })
    
    def __post_init__(self):
        if not self.symbol:
            raise ValueError("symbol cannot be empty")
            
        if not isinstance(self.train_ratio, (int, float)) or isinstance(self.train_ratio, bool):
            raise ValueError("train_ratio must be a number")
        if not isinstance(self.validation_ratio, (int, float)) or isinstance(self.validation_ratio, bool):
            raise ValueError("validation_ratio must be a number")
        if not isinstance(self.test_ratio, (int, float)) or isinstance(self.test_ratio, bool):
            raise ValueError("test_ratio must be a number")
            
        if self.train_ratio <= 0:
            raise ValueError("train_ratio must be > 0")
        if self.validation_ratio <= 0:
            raise ValueError("validation_ratio must be > 0")
        if self.test_ratio <= 0:
            raise ValueError("test_ratio must be > 0")
            
        import math
        if not math.isfinite(self.train_ratio) or not math.isfinite(self.validation_ratio) or not math.isfinite(self.test_ratio):
            raise ValueError("Split ratios must be finite floats")
        if not math.isfinite(self.min_trade_rate):
            raise ValueError("min_trade_rate must be finite float")
            
        total_ratio = self.train_ratio + self.validation_ratio + self.test_ratio
        if not math.isclose(total_ratio, 1.0, rel_tol=1e-5):
            raise ValueError(f"Split ratios must sum to 1.0, got {total_ratio}")
            
        if self.purge_candles < 0:
            raise ValueError("purge_candles must be >= 0")
            
        if not isinstance(self.min_trade_rate, (int, float)) or isinstance(self.min_trade_rate, bool):
            raise ValueError("min_trade_rate must be a number")
        if not (0 <= self.min_trade_rate <= 1):
            raise ValueError("min_trade_rate must be between 0 and 1 inclusive")
            
        if self.labeling_method not in ["triple_barrier"]:
            raise ValueError(f"Unsupported labeling_method: {self.labeling_method}")
            
        if not isinstance(self.xgboost_params, dict):
            raise ValueError("xgboost_params must be a dictionary")
            
        if self.xgboost_params.get("objective") != "multi:softprob":
            raise ValueError("XGBoost objective must be 'multi:softprob'")
            
        if self.xgboost_params.get("num_class") != 3:
            raise ValueError("XGBoost num_class must be 3")
            
        if not isinstance(self.include_muhurat, bool):
            raise ValueError("include_muhurat must be a boolean")
            
        if not isinstance(self.session_timezone, str) or not self.session_timezone:
            raise ValueError("session_timezone must be a non-empty string")
            
        if not isinstance(self.session_start, str):
            raise ValueError("session_start must be a string in HH:MM format")
            
        if not isinstance(self.session_end, str):
            raise ValueError("session_end must be a string in HH:MM format")

        try:
            try:
                from zoneinfo import ZoneInfo
                ZoneInfo(self.session_timezone)
            except ImportError:
                import pytz
                pytz.timezone(self.session_timezone)
        except Exception:
            raise ValueError(f"Invalid session_timezone: {self.session_timezone}")
            
        from datetime import datetime
        try:
            start_t = datetime.strptime(self.session_start, "%H:%M").time()
            end_t = datetime.strptime(self.session_end, "%H:%M").time()
            if start_t >= end_t:
                raise ValueError("session_start must be before session_end")
        except ValueError as e:
            if "session_start" in str(e):
                raise
            raise ValueError(f"Invalid session time format. Use HH:MM: {e}")

import os
from dataclasses import dataclass
from datetime import datetime
from dotenv import load_dotenv

load_dotenv()

@dataclass
class Settings:
    """
    Core Configuration for QuantEngine Entry AI.
    
    TIMING CONVENTION:
    Prediction at candle T is made AFTER candle T has closed.
    Entry price = open[T+1].
    Features use data through T.
    Labels evaluate outcome from open[T+1].
    """
    database_host: str = os.getenv("DATABASE_HOST", "localhost")
    database_port: str = os.getenv("DATABASE_PORT", "5432")
    database_name: str = os.getenv("DATABASE_NAME", "trading_market_data")
    database_user: str = os.getenv("DATABASE_USER", "root")
    database_password: str = os.getenv("DATABASE_PASSWORD", "root")

    underlyings: list[str] = None
    
    session_gap_minutes: int = int(os.getenv("SESSION_GAP_MINUTES", "90"))
    
    random_seed: int = int(os.getenv("RANDOM_SEED", "42"))
    
    train_start: datetime = None
    train_end: datetime = None
    validation_start: datetime = None
    validation_end: datetime = None
    test_start: datetime = None
    test_end: datetime = None
    
    prediction_threshold: float = float(os.getenv("PREDICTION_THRESHOLD", "0.65"))
    model_type: str = os.getenv("MODEL_TYPE", "xgboost")

    def __post_init__(self):
        underlyings_str = os.getenv("UNDERLYINGS", "NIFTY")
        if self.underlyings is None:
            self.underlyings = [u.strip() for u in underlyings_str.split(",")]
            
        def parse_date(date_str: str) -> datetime:
            return datetime.strptime(date_str, "%Y-%m-%d") if date_str else None

        if self.train_start is None:
            self.train_start = parse_date(os.getenv("TRAIN_START"))
            self.train_end = parse_date(os.getenv("TRAIN_END"))
            self.validation_start = parse_date(os.getenv("VALIDATION_START"))
            self.validation_end = parse_date(os.getenv("VALIDATION_END"))
            self.test_start = parse_date(os.getenv("TEST_START"))
            self.test_end = parse_date(os.getenv("TEST_END"))

_settings = None

def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

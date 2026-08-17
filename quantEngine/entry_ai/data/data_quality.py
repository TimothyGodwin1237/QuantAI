from dataclasses import dataclass

@dataclass(frozen=True)
class TrainingDataQualityReport:
    """
    Diagnostic report for the Training Data Eligibility layer.
    Note: Individual exclusion counters (outside_session, muhurat, invalid_ohlc, duplicates) 
    may overlap because a single row can violate multiple rules.
    Therefore, `excluded_rows` represents the actual number of *unique* rows removed, 
    and is not necessarily the sum of the individual counters.
    """
    raw_rows: int
    eligible_rows: int
    excluded_rows: int
    
    excluded_outside_session: int
    excluded_muhurat: int
    excluded_invalid_ohlc: int
    excluded_duplicates: int
    
    trading_days: int
    eligible_trading_days: int
    missing_interval_count: int

import pytest
from db.connection import health_check, get_engine
from sqlalchemy import text

def test_health_check():
    """Test that the database health check passes."""
    assert health_check() is True

def test_query_raw_table():
    """Test that we can read from raw_underlying_candles."""
    engine = get_engine()
    try:
        with engine.connect() as conn:
            # Query just one row to verify table exists and is readable
            result = conn.execute(text("SELECT symbol, timestamp, open, high, low, close FROM raw_underlying_candles LIMIT 1"))
            row = result.fetchone()
            assert row is not None
            assert 'NIFTY' in row[0]  # Just ensure it's reading the expected data
    finally:
        engine.dispose()

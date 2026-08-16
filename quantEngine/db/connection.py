from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
import logging

from config.settings import get_settings

logger = logging.getLogger(__name__)

def get_engine() -> Engine:
    """
    Create and return a SQLAlchemy Engine connected to the PostgreSQL database.
    """
    settings = get_settings()
    url = f"postgresql+psycopg://{settings.database_user}:{settings.database_password}@{settings.database_host}:{settings.database_port}/{settings.database_name}"
    
    engine = create_engine(
        url,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True
    )
    return engine

def health_check() -> bool:
    """
    Perform a simple health check query.
    Returns True if connection is successful.
    """
    engine = get_engine()
    try:
        with engine.connect() as conn:
            result = conn.execute(text("SELECT 1"))
            return result.scalar() == 1
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        return False
    finally:
        engine.dispose()

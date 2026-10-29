"""Model database access without imports from sibling project packages."""
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL
from entry_ai.config.settings import get_settings

def get_engine():
    settings=get_settings()
    url=URL.create('postgresql+psycopg',username=settings.database_user,password=settings.database_password,
        host=settings.database_host,port=int(settings.database_port),database=settings.database_name)
    return create_engine(url,pool_size=5,max_overflow=10,pool_pre_ping=True)

def health_check():
    engine=get_engine()
    try:
        with engine.connect() as connection:
            return connection.execute(text('SELECT 1')).scalar()==1
    except Exception:
        return False
    finally:
        engine.dispose()

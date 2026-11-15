"""Credentials are reused; SQL writes are confined to this engine's tables."""
import os
from pathlib import Path

from dotenv import dotenv_values
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parents[1]


def database_url():
    explicit = os.environ.get('RULE_ENGINE_DATABASE_URL')
    if explicit:
        return explicit
    settings = {**dotenv_values(WORKSPACE/'strategyMonitorAPI'/'.env'), **os.environ}
    return URL.create('postgresql+pg8000', username=settings.get('DB_USER', 'root'),
        password=settings.get('DB_PASSWORD', 'root'), host=settings.get('DB_HOST', 'localhost'),
        port=int(settings.get('DB_PORT', 5432)), database=settings.get('DB_NAME', 'trading_market_data'))


def make_engine(url=None):
    options = {'connect_args':{'check_same_thread':False}} if str(url).startswith('sqlite') else {'pool_pre_ping':True}
    return create_engine(url or database_url(), **options)


def migrate(engine):
    if engine.dialect.name != 'postgresql':
        raise ValueError('Production migrations require PostgreSQL')
    with engine.begin() as conn:
        conn.execute(text('SELECT pg_advisory_xact_lock(764923120)'))
        for path in sorted((ROOT/'migrations').glob('*.sql')):
            sql=path.read_text(encoding='utf-8')
            # Files contain plain DDL statements, without stored-function bodies.
            for statement in sql.split(';'):
                if statement.strip():conn.execute(text(statement))

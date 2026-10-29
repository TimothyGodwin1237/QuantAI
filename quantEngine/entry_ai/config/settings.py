"""Entry AI's standalone environment configuration."""
import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()

@dataclass(frozen=True)
class Settings:
    database_host: str = os.getenv('DATABASE_HOST', 'localhost')
    database_port: str = os.getenv('DATABASE_PORT', '5432')
    database_name: str = os.getenv('DATABASE_NAME', 'trading_market_data')
    database_user: str = os.getenv('DATABASE_USER', 'root')
    database_password: str = os.getenv('DATABASE_PASSWORD', 'root')
    session_gap_minutes: int = int(os.getenv('SESSION_GAP_MINUTES', '90'))

def get_settings():
    return Settings()

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    database_url: str = "sqlite:///data/local/fields-clue.sqlite3"

    @field_validator("database_url", mode="before")
    @classmethod
    def default_database(cls, value):
        return value or "sqlite:///data/local/fields-clue.sqlite3"

from pathlib import Path

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]

    forecast_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="ShortTerm_Forecast_OPENAPI_KEY"
    )
    ncpms_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="NCPMS_OPENAPI_KEY"
    )
    kakao_rest_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""

    database_url: str = "sqlite:///data/local/fields-clue.sqlite3"

    @field_validator("database_url", mode="before")
    @classmethod
    def default_database(cls, value):
        return value or "sqlite:///data/local/fields-clue.sqlite3"

import os
from pathlib import Path

from pydantic import Field, SecretStr, field_validator, model_validator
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
    pesticide_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="Pesticide_Registration_OPENAPI_KEY"
    )
    # 국립농업과학원 SoilEnviron OpenAPI (비료사용처방·표준사용량·토양검정 화학성), one key.
    soil_environ_api_key: SecretStr = Field(
        default=SecretStr(""), validation_alias="SoilEnviron_OPENAPI_KEY"
    )
    kakao_rest_api_key: SecretStr = SecretStr("")
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = ""
    # Optional: a different model for the photo check only (empty = OPENAI_MODEL).
    openai_vision_model: str = ""
    demo_auth_enabled: bool = Field(
        default_factory=lambda: os.environ.get("RENDER", "").lower() == "true"
    )
    demo_admin_password: SecretStr = SecretStr("")
    demo_reviewer_password: SecretStr = SecretStr("")
    demo_public_review_enabled: bool = False
    demo_session_minutes: int = Field(default=120, ge=5, le=240)
    demo_geocode_daily_limit: int = Field(default=100, ge=0, le=10000)
    demo_forecast_daily_limit: int = Field(default=100, ge=0, le=10000)
    demo_soil_daily_limit: int = Field(default=50, ge=0, le=10000)
    demo_ai_daily_limit: int = Field(default=20, ge=0, le=1000)
    # AI calls per minute across the whole site (all users). Raise for an event where several
    # people try the app at once; the daily limits still cap the cost.
    demo_ai_minute_limit: int = Field(default=3, ge=1, le=60)
    # Visitors enter with a nickname, get their own farms, and read the shared demo farms.
    demo_visitor_enabled: bool = True
    # Days a symptom record must age before its weather is compared with new forecasts.
    pattern_min_gap_days: int = Field(default=1, ge=0, le=365)
    # Shared secret for the daily all-farms weather comparison (POST /jobs/weather-pattern).
    # Empty turns the endpoint off. The scheduler (GitHub Actions) sends it in X-Job-Token.
    pattern_job_token: SecretStr = SecretStr("")
    demo_visitor_farm_limit: int = Field(default=5, ge=0, le=20)
    demo_visitor_ai_daily_limit: int = Field(default=5, ge=0, le=100)
    demo_visitor_photo_daily_limit: int = Field(default=20, ge=0, le=500)

    database_url: str = "sqlite:///data/local/fields-clue.sqlite3"

    @model_validator(mode="after")
    def require_render_auth(self):
        if os.environ.get("RENDER", "").lower() == "true":
            self.demo_auth_enabled = True
        return self

    @field_validator("database_url", mode="before")
    @classmethod
    def default_database(cls, value):
        return value or "sqlite:///data/local/fields-clue.sqlite3"

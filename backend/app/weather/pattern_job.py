"""Run the daily weather-pattern comparison once for every eligible farm (operator command).

    uv run --no-sync python -m app.weather.pattern_job

Uses DATABASE_URL, FORECAST_API_KEY and PATTERN_MIN_GAP_DAYS from the environment. Alerts are
deduplicated per case and day, so a second run on the same day adds nothing. The scheduled
GitHub Actions job calls POST /jobs/weather-pattern instead (docs/weather-pattern-job.md).
"""

import json
from datetime import UTC, datetime

from app.config import Settings
from app.database import database_engine
from app.weather.pattern import KmaPattern, PatternRules, check_all


def main() -> int:
    settings = Settings()
    engine = database_engine(settings.database_url)
    try:
        result = check_all(
            engine, KmaPattern(settings.forecast_api_key.get_secret_value().strip()),
            datetime.now(UTC), PatternRules(min_gap_days=settings.pattern_min_gap_days),
        )
    finally:
        engine.dispose()
    print(json.dumps(result, ensure_ascii=False))
    return 1 if result["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

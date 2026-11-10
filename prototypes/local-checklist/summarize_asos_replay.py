"""Summarize observed weather before the 2023 Andong pepper survey."""

import argparse
import csv
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

SURVEY_START = date(2023, 8, 1)
STATION = "136"
WINDOWS = (7, 14, 30)
DEFAULT_CSV = Path("data/local/andong_asos_136_20230601_20230731.csv")


def read_observations(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        fields = {"tm", "stnId", "avgTa", "sumRn", "avgRhm"}
        if not fields.issubset(reader.fieldnames or ()):
            raise ValueError("CSV 필수 열: tm, stnId, avgTa, sumRn, avgRhm")

        observations = {}
        for row in reader:
            day = date.fromisoformat(row["tm"])
            if row["stnId"] != STATION or day in observations:
                raise ValueError(f"관측소 번호가 다르거나 날짜가 중복됩니다: {day}")
            observations[day] = row
    return observations


def numbers(rows, field):
    values = []
    for row in rows:
        raw = row[field]
        if raw is None:
            raise ValueError(f"CSV 행에 {field} 열이 없습니다: {row['tm']}")
        if raw.strip():
            number = Decimal(raw)
            if not number.is_finite():
                raise ValueError(f"유한한 숫자가 필요합니다: {row['tm']} {field}")
            values.append(number)
    return values


def mean(values):
    return round(float(sum(values) / len(values)), 1) if values else None


def summarize(observations, days):
    start = SURVEY_START - timedelta(days=days)
    dates = [start + timedelta(days=offset) for offset in range(days)]
    missing = [day.isoformat() for day in dates if day not in observations]
    if missing:
        raise ValueError(f"{days}일 구간에 누락된 날짜: {', '.join(missing)}")
    rows = [observations[day] for day in dates]
    rain = numbers(rows, "sumRn")
    if any(value < 0 for value in rain):
        raise ValueError("음수 강수량은 원본 자료를 확인해야 합니다.")
    temperature = numbers(rows, "avgTa")
    humidity = numbers(rows, "avgRhm")
    return {
        "days": days,
        "start": start.isoformat(),
        "end": dates[-1].isoformat(),
        "recorded_rain_sum_mm": float(sum(rain)) if rain else None,
        "positive_rain_days": sum(value > 0 for value in rain),
        "blank_rain_days": days - len(rain),
        "mean_temperature_c": mean(temperature),
        "temperature_observation_days": len(temperature),
        "mean_relative_humidity_pct": mean(humidity),
        "humidity_observation_days": len(humidity),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_CSV)
    args = parser.parse_args()
    try:
        observations = read_observations(args.input)
        windows = [summarize(observations, days) for days in WINDOWS]
    except (OSError, ValueError, TypeError, InvalidOperation) as exc:
        parser.exit(1, f"ASOS 요약 실패: {exc}\n")

    print(json.dumps({
        "station_id": STATION,
        "survey_start_excluded": SURVEY_START.isoformat(),
        "data_type": "ASOS daily observations",
        "windows": windows,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Offline regression checks for the merged ASOS prototype; no real API key."""

import csv
import importlib.util
import io
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

PROTOTYPES = Path(__file__).resolve().parents[2] / "prototypes/local-checklist"


def load(name):
    spec = importlib.util.spec_from_file_location(name, PROTOTYPES / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_asos_mock_response_and_blank_zero_distinction(monkeypatch):
    module = load("fetch_asos_daily")
    start = date(2023, 7, 26)
    rows = [
        {
            "tm": (start + timedelta(days=i)).isoformat(),
            "stnId": "136",
            "avgTa": "25",
            "avgRhm": "80",
            "sumRn": "0" if i == 0 else "3.8" if i == 1 else "",
        }
        for i in range(7)
    ]
    data = {"response": {"header": {"resultCode": "00"}, "body": {"items": {"item": rows}}}}
    monkeypatch.setattr(
        module, "urlopen", lambda *args, **kwargs: io.BytesIO(json.dumps(data).encode())
    )
    fetched = module.fetch_rows("synthetic-key", "136", start, start + timedelta(days=6))
    validated = module.validate_rows(fetched, "136", start, start + timedelta(days=6))
    assert validated[0]["sumRn"] == "0" and validated[2]["sumRn"] == ""
    assert list(module.summarize(validated))[0]["blank_rain_days"] == 4
    with pytest.raises(ValueError):
        module.validate_rows(fetched[:-1], "136", start, start + timedelta(days=6))


def test_asos_replay_excludes_survey_day(tmp_path):
    module = load("summarize_asos_replay")
    path = tmp_path / "synthetic.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["tm", "stnId", "avgTa", "sumRn", "avgRhm"])
        writer.writeheader()
        for i in range(31):
            day = date(2023, 7, 2) + timedelta(days=i)
            writer.writerow(
                {
                    "tm": day.isoformat(),
                    "stnId": "136",
                    "avgTa": "25",
                    "sumRn": "999" if day == date(2023, 8, 1) else "0",
                    "avgRhm": "80",
                }
            )
    observations = module.read_observations(path)
    for days in (7, 14, 30):
        result = module.summarize(observations, days)
        assert result["end"] == "2023-07-31"
        assert result["recorded_rain_sum_mm"] == 0
        assert result["temperature_observation_days"] == days
        assert result["mean_relative_humidity_pct"] == 80

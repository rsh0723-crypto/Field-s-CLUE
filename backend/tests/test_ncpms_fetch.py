"""NCPMS fetch for another scoped disease, fake HTTPS responses only."""

import io
import json
from datetime import UTC, datetime

import pytest

from app.knowledge.official_passages import LoadError, fetch_ncpms, search_ncpms

KEY = "synthetic-ncpms-key"


class Opener:
    def __init__(self, body):
        self.body, self.urls = body, []

    def open(self, request, timeout):
        self.urls.append(request.full_url)
        stream = io.BytesIO(json.dumps(self.body, ensure_ascii=False).encode())
        return _Ctx(stream)


class _Ctx:
    def __init__(self, stream):
        self.stream = stream

    def __enter__(self):
        return self.stream

    def __exit__(self, *exc):
        return False


DETAIL = {"service": {"cropName": "고추", "sickNameKor": "역병", "sickKey": "D00000999",
                      "symptoms": "<p>합성 증상 문단</p>", "developmentCondition": "합성 발생 문단",
                      "preventionMethod": "- 합성 방제 1\n- 합성 방제 2"}}


def test_search_lists_sick_keys_for_a_person_to_pick():
    opener = Opener({"service": {"list": [
        {"cropName": "고추", "sickNameKor": "역병", "sickKey": "D00000999"},
        {"cropName": "토마토", "sickNameKor": "역병", "sickKey": "D00000111"}]}})
    found = search_ncpms(KEY, "고추", "역병", opener)
    assert [row["sickKey"] for row in found] == ["D00000999", "D00000111"]
    assert opener.urls[0].startswith("https://ncpms.rda.go.kr/") and "SVC01" in opener.urls[0]


def test_fetch_builds_a_scoped_manifest():
    opener = Opener(DETAIL)
    manifest = fetch_ncpms(KEY, "고추", "역병", "D00000999", datetime(2026, 11, 23, tzinfo=UTC),
                           opener)
    assert manifest.source.topic == "역병" and manifest.source.id.startswith("NCPMS-D00000999-")
    assert "고추 역병" in manifest.source.title and manifest.source.license_status == "confirmed"
    locators = [p.locator for p in manifest.passages]
    assert "SVC05 sickKey D00000999 · 방제방법(preventionMethod) · 문단 2" in locators
    assert manifest.passages[0].text == "합성 증상 문단"


@pytest.mark.parametrize("crop, topic, key, body", [
    ("고추", "역병", "D00000999", {"service": {**DETAIL["service"], "sickNameKor": "탄저병"}}),
    ("고추", "역병", "bad", DETAIL),
    ("고추", "흰가루병", "D00000999", DETAIL),
])
def test_fetch_refuses_mismatches(crop, topic, key, body):
    with pytest.raises(LoadError):
        fetch_ncpms(KEY, crop, topic, key, datetime.now(UTC), Opener(body))

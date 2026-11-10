import copy
from datetime import datetime, timedelta

import pytest
from test_records import connect

from app import checklists

NOW = datetime.fromisoformat("2026-11-08T12:00:00+09:00")


def sources(rain=False, release="0800"):
    rows = []
    for hour in ("0900", "1200", "1500"):
        for category, value in {
            "TMP": "12",
            "REH": "80",
            "POP": "30",
            "PTY": "1" if rain else "0",
            "PCP": "1mm 미만" if rain else "0",
        }.items():
            rows.append(
                {
                    "baseDate": "20261108",
                    "baseTime": release,
                    "nx": 91,
                    "ny": 107,
                    "fcstDate": "20261109",
                    "fcstTime": hour,
                    "category": category,
                    "fcstValue": value,
                }
            )
    return {
        "confirmed_mapping": True,
        "ncpms": {
            "service": {
                "cropName": "고추",
                "sickNameKor": "탄저병",
                "symptoms": "합성 증상<br/>확인",
                "developmentCondition": "합성 근거",
            }
        },
        "forecast": {
            "response": {
                "header": {"resultCode": "00"},
                "body": {"totalCount": len(rows), "items": {"item": rows}},
            }
        },
    }


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr(checklists, "utc_now", lambda: NOW)


def farm(client, name="합성밭"):
    return client.post("/farms", json={"name": name, "planted_on": "2026-04-01"}).json()["id"]


def test_generation_persistence_regeneration_and_scope(app_url):
    with connect(app_url) as client:
        fid, other = farm(client), farm(client, "다른 밭")
        path = f"/farms/{fid}/checklists"
        assert client.get(path + "/latest").json() is None
        doc = client.post(path + "/import", json=sources(True)).json()
        assert doc["remaining"] == 3
        assert doc["items"][0]["evidence"]["text"] == "합성 증상\n확인"
        assert doc["official_prediction"] is False
        assert client.post(path + "/import", json=sources(True)).json()["id"] == doc["id"]
        item = doc["items"][0]
        status = f"{path}/tasks/{item['id']}/status"
        assert client.patch(status, json={"status": "done", "version": 1}).status_code == 200
        assert client.patch(status, json={"status": "later", "version": 1}).status_code == 409
        assert client.patch(status, json={"status": "bad", "version": 2}).status_code == 422
        assert client.patch(status, json={"status": "done", "version": 2}).json()["version"] == 2
        rain = doc["items"][-1]
        client.patch(f"{path}/tasks/{rain['id']}/status", json={"status": "done", "version": 1})
        new = client.post(path + "/import", json=sources(True, "1100")).json()
        assert new["items"][0]["status"] == "done"
        assert new["items"][-1]["status"] == "pending"
        assert new["items"][-1]["id"] != rain["id"]
        assert (
            client.patch(
                f"/farms/{other}/checklists/tasks/{item['id']}/status",
                json={"status": "done", "version": 2},
            ).status_code
            == 404
        )
        assert client.get(f"{path}/tasks/{item['id']}/history").json()[-1]["source"] == "web"
        assert client.get(f"/farms/{other}/checklists/latest").json() is None
    with connect(app_url) as restarted:
        assert restarted.get(path + "/latest").json()["items"][0]["status"] == "done"


def test_legacy_import_only_seeds_new_tasks(app_url):
    body = sources()
    body["legacy_responses"] = {
        "schema_version": 1,
        "responses": [
            {
                "key": "farm:4717031022:91:107|disease:D00000195|basic:inspect-fruit",
                "status_code": "done",
                "updated_at_kst": "2026-11-08T11:00:00+09:00",
            }
        ],
    }
    with connect(app_url) as client:
        fid = farm(client)
        path = f"/farms/{fid}/checklists"
        doc = client.post(path + "/import", json=body).json()
        task = doc["items"][0]
        assert task["status"] == "done"
        history = client.get(f"{path}/tasks/{task['id']}/history").json()
        assert history[0]["source"] == "legacy_import"
        client.patch(f"{path}/tasks/{task['id']}/status", json={"status": "later", "version": 1})
        body["forecast"] = sources(release="1100")["forecast"]
        doc = client.post(path + "/import", json=body).json()
        assert doc["items"][0]["status"] == "later"


@pytest.mark.parametrize(
    "case",
    [
        "unknown",
        "duplicate",
        "missing",
        "mixed",
        "partial",
        "crop",
        "nan",
        "future",
        "badlegacy",
        "empty",
        "unconfirmed",
    ],
)
def test_bad_sources_rejected_without_mutation(app_url, case):
    body = sources()
    rows = body["forecast"]["response"]["body"]["items"]["item"]
    if case == "unknown":
        rows[3]["fcstValue"] = "unknown"
    elif case == "duplicate":
        rows[1] = copy.deepcopy(rows[0])
    elif case == "missing":
        rows[1]["category"] = "SKY"
    elif case == "mixed":
        rows[1]["nx"] = 90
    elif case == "partial":
        body["forecast"]["response"]["body"]["totalCount"] = 500
    elif case == "crop":
        body["ncpms"]["service"]["cropName"] = "사과"
    elif case == "nan":
        rows[0]["fcstValue"] = "NaN"
    elif case == "future":
        for row in rows:
            row["baseDate"] = "20261110"
    elif case == "badlegacy":
        body["legacy_responses"] = {
            "schema_version": 1,
            "responses": [
                {
                    "key": "other-farm",
                    "status_code": "done",
                    "updated_at_kst": "2026-11-08T11:00:00+09:00",
                }
            ],
        }
    elif case == "empty":
        body["ncpms"] = {}
    elif case == "unconfirmed":
        body["confirmed_mapping"] = False
    with connect(app_url) as client:
        path = f"/farms/{farm(client)}/checklists"
        assert client.post(path + "/import", json=body).status_code == 422
        assert client.get(path + "/latest").json() is None


def test_expired_source_and_size_limit(app_url, monkeypatch):
    monkeypatch.setattr(checklists, "utc_now", lambda: NOW + timedelta(days=5))
    with connect(app_url) as client:
        path = f"/farms/{farm(client)}/checklists"
        doc = client.post(path + "/import", json=sources(True)).json()
        assert len(doc["items"]) == 2
        assert doc["forecast"]["expired"] is True
        assert doc["forecast"]["selected_points"] == 0
        assert (
            client.post(path + "/import", content=b"x" * (checklists.MAX_BODY + 1)).status_code
            == 413
        )


def test_legacy_dotnet_rain_key_and_utc_metadata(app_url):
    body = sources(True)
    body["legacy_responses"] = {
        "schema_version": 1,
        "responses": [
            {
                "key": (
                    "farm:4717031022:91:107|disease:D00000195|"
                    "rain:2026-11-08T08:00:00.0000000+09:00"
                ),
                "status_code": "done",
                "updated_at_kst": "2026-11-08T11:00:00+09:00",
            }
        ],
    }
    with connect(app_url) as client:
        path = f"/farms/{farm(client)}/checklists"
        doc = client.post(path + "/import", json=body).json()
        assert doc["items"][-1]["status"] == "done"
        assert datetime.fromisoformat(doc["generated_at"]) == NOW
        assert doc["forecast"]["superseded"] is True
        history = client.get(f"{path}/tasks/{doc['items'][-1]['id']}/history").json()
        assert datetime.fromisoformat(history[0]["changed_at"]) == NOW - timedelta(hours=1)
        new = client.post(path + "/import", json=sources(True, "1100")).json()
        # Re-importing an older release must not replace the latest release.
        client.post(path + "/import", json=sources(True))
        assert client.get(path + "/latest").json()["id"] == new["id"]

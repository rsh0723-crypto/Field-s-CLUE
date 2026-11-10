from pathlib import Path
from uuid import uuid4
from xml.etree.ElementTree import Element, SubElement, tostring

import pytest
from alembic import command
from alembic.config import Config
from test_checklists import farm, sources
from test_records import connect

from app import soil


def xml(values):
    root = Element("response")
    header = SubElement(root, "header")
    SubElement(header, "result_Code").text = "200"
    SubElement(header, "result_Msg").text = "정상"
    item = SubElement(SubElement(SubElement(root, "body"), "items"), "item")
    for key, value in values.items():
        SubElement(item, key).text = str(value)
    return tostring(root, encoding="unicode")


def data():
    region = {"stdg_Cd": "4717031022", "bjd_Nm": "합성 시험면"}
    drainage = region | dict(zip(soil.DRAINAGE, [10, 20, 3, 4, 0, 1, 0], strict=True))
    suitability = (
        region
        | {"soil_Crop_Cd": "CR022", "soil_Crop_Nm": "고추"}
        | dict(zip(soil.SUITABILITY, [5, 10, 20, 3, 0], strict=True))
    )
    return drainage, suitability


def body():
    d, s = data()
    return {
        "drainage_xml": xml(d),
        "suitability_xml": xml(s),
        "confirmed_mapping": True,
        "version": 0,
    }


def test_import_restart_isolation_conflicts_and_no_checklist_change(app_url):
    with connect(app_url) as client:
        fid, other = farm(client), farm(client, "다른 합성밭")
        base = f"/farms/{fid}/soil"
        assert client.get(base).json() is None
        checklist_base = f"/farms/{fid}/checklists"
        old = client.post(checklist_base + "/import", json=sources()).json()
        payload = body()
        response = client.post(base + "/import", json=payload)
        assert response.status_code == 200, response.text
        doc = response.json()
        assert doc["version"] == 1
        assert doc["resolution"] == "regional_statistics"
        assert doc["reference_date"] is None
        assert doc["drainage"]["total_ha"] == "38"
        assert doc["suitability"]["total_ha"] == "38"
        assert doc["drainage"]["areas"][4]["area_ha"] == "0"
        assert client.get(f"/farms/{other}/soil").json() is None
        assert client.post(base + "/import", json=payload).status_code == 409
        payload["version"] = 1
        same = client.post(base + "/import", json=payload).json()
        assert same["version"] == 1 and same["imported_at"] == doc["imported_at"]
        payload["drainage_xml"] = payload["drainage_xml"].replace(
            "<well_Drain_Area>20</well_Drain_Area>", "<well_Drain_Area>21</well_Drain_Area>"
        )
        updated = client.post(base + "/import", json=payload).json()
        assert updated["version"] == 2
        assert updated["drainage"]["total_ha"] == "39"
        assert client.post(base + "/import", json=payload).status_code == 409
        assert client.get(checklist_base + "/latest").json()["id"] == old["id"]
        assert client.get(f"/farms/{uuid4()}/soil").status_code == 404
    with connect(app_url) as restarted:
        assert restarted.get(base).json()["version"] == 2


@pytest.mark.parametrize(
    "case",
    [
        "region",
        "region_name",
        "crop",
        "duplicate",
        "missing",
        "nested",
        "error",
        "negative",
        "nan",
        "infinite",
        "exponent",
        "tiny",
        "large",
        "text",
        "empty",
        "dtd",
        "unconfirmed",
        "wrong_code",
        "swapped",
        "many_nodes",
        "malformed",
    ],
)
def test_invalid_input_does_not_replace_saved_soil(app_url, case):
    d, s = data()
    bad = body()
    if case == "region":
        s["stdg_Cd"] = "4717031000"
    elif case == "region_name":
        s["bjd_Nm"] = "다른 합성면"
    elif case == "crop":
        s["soil_Crop_Cd"] = "CR001"
    elif case in {"negative", "nan", "infinite", "exponent", "tiny", "large", "text", "empty"}:
        d["well_Drain_Area"] = {
            "negative": "-1",
            "nan": "NaN",
            "infinite": "Infinity",
            "exponent": "0e99999999",
            "tiny": "1e-99999999",
            "large": "1000000001",
            "text": "abc",
            "empty": "",
        }[case]
    elif case == "wrong_code":
        d["stdg_Cd"] = "123"
    bad["drainage_xml"], bad["suitability_xml"] = xml(d), xml(s)
    if case == "duplicate":
        bad["drainage_xml"] = bad["drainage_xml"].replace(
            "</item>", "<stdg_Cd>4717031022</stdg_Cd></item>"
        )
    elif case == "missing":
        bad["drainage_xml"] = bad["drainage_xml"].replace(
            "<well_Drain_Area>20</well_Drain_Area>", ""
        )
    elif case == "nested":
        bad["drainage_xml"] = bad["drainage_xml"].replace(
            "<well_Drain_Area>20</well_Drain_Area>", "<well_Drain_Area><x>20</x></well_Drain_Area>"
        )
    elif case == "error":
        bad["drainage_xml"] = bad["drainage_xml"].replace("<result_Code>200", "<result_Code>301")
    elif case == "dtd":
        bad["drainage_xml"] = (
            '<!DOCTYPE response [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + bad["drainage_xml"]
        )
    elif case == "unconfirmed":
        bad["confirmed_mapping"] = False
    elif case == "swapped":
        bad["drainage_xml"], bad["suitability_xml"] = bad["suitability_xml"], bad["drainage_xml"]
    elif case == "many_nodes":
        bad["drainage_xml"] = bad["drainage_xml"].replace(
            "</response>", "<x/>" * 2000 + "</response>"
        )
    elif case == "malformed":
        bad["drainage_xml"] = "<response"
    with connect(app_url) as client:
        base = f"/farms/{farm(client)}/soil"
        previous = client.post(base + "/import", json=body()).json()
        bad["version"] = 1
        assert client.post(base + "/import", json=bad).status_code == 422
        assert client.get(base).json() == previous


def test_zero_decimal_bom_namespace_and_size_limits(app_url):
    d, s = data()
    for key in soil.DRAINAGE:
        d[key] = "0"
    s["high_Suit_Area"] = "5.125"
    payload = body() | {
        "drainage_xml": "\ufeff" + xml(d),
        "suitability_xml": xml(s).replace("<response>", '<response xmlns="urn:synthetic-test">'),
    }
    with connect(app_url) as client:
        base = f"/farms/{farm(client)}/soil"
        doc = client.post(base + "/import", json=payload).json()
        assert doc["drainage"]["total_ha"] == "0"
        assert doc["suitability"]["total_ha"] == "38.125"
        assert client.post(base + "/import", content=b"x" * (soil.MAX_BODY + 1)).status_code == 413
        assert (
            client.post(base + "/import", json=payload | {"drainage_xml": "x" * 100001}).status_code
            == 422
        )


def test_0003_preserves_existing_records(tmp_path, monkeypatch):
    url = f"sqlite:///{tmp_path / 'upgrade.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0002")
    with connect(url) as client:
        fid = farm(client)
        record = client.post(
            f"/farms/{fid}/records",
            json={"recorded_on": "2026-07-01", "kind": "other", "notes": "합성 이전 기록"},
        ).json()
        checklist_base = f"/farms/{fid}/checklists"
        checklist = client.post(checklist_base + "/import", json=sources()).json()
        item = checklist["items"][0]
        assert (
            client.patch(
                checklist_base + f"/tasks/{item['id']}/status",
                json={"status": "done", "version": 1},
            ).status_code
            == 200
        )
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with connect(url) as client:
        assert client.get(f"/farms/{fid}/records").json()[0]["id"] == record["id"]
        preserved = client.get(checklist_base + "/latest").json()
        assert preserved["id"] == checklist["id"]
        assert preserved["items"][0]["status"] == "done"
        assert client.post(f"/farms/{fid}/soil/import", json=body()).status_code == 200

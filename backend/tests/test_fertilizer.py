"""Fertilizer guidance: parcel code from the farm's own address search, consent, official values.

Fake Kakao and fake soil service responses only; the parcel number never leaves the server.
"""

import io
import json
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_checklists import farm

from app import geocoding
from app.config import Settings
from app.fertilizer import farm_parcels, farm_soil_tests, soil_test
from app.main import create_app

KAKAO = "synthetic-kakao-key"
SOIL = "synthetic%2Bsoil%3Dkey"
PNU = "5271033027106720012"
LOT = "합성도 합성군 합성면 합성리 672-12"


def kakao_document(**lot):
    return {"address_name": "합성도 합성군 합성면 합성리 672-12", "address_type": "REGION_ADDR",
            "x": "127.0", "y": "35.8",
            "address": {"address_name": LOT, "b_code": "5271033027", "mountain_yn": "N",
                        "main_address_no": "672", "sub_address_no": "12"} | lot}


def test_parcel_number_comes_from_the_lot_address():
    assert geocoding.parcel_of(kakao_document()) == (PNU, LOT)
    assert geocoding.parcel_of(kakao_document(mountain_yn="Y"))[0] == "5271033027206720012"
    assert geocoding.parcel_of(kakao_document(sub_address_no=""))[0] == "5271033027106720000"
    assert geocoding.parcel_of(kakao_document(b_code="12"))[0] is None
    assert geocoding.parcel_of({"address": None}) == (None, None)


class Ctx:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return io.BytesIO(self.body.encode())

    def __exit__(self, *exc):
        return False


EXAM = ("<response><header><Result_Code>200</Result_Code></header><body><items>{}</items>"
        "</body></response>")
ITEM = ("<item><PNU_Cd>{pnu}</PNU_Cd><PNU_Nm>주소</PNU_Nm><Any_Year>{year}</Any_Year>"
        "<Exam_Day>{day}</Exam_Day><Exam_Type>1</Exam_Type><ACID>5.9</ACID><OM>28.3</OM>"
        "<VLDPHA>55.3</VLDPHA><POSIFERT_K>0.179</POSIFERT_K><POSIFERT_CA>3.77</POSIFERT_CA>"
        "<POSIFERT_MG>0.91</POSIFERT_MG><VLDSIA>59</VLDSIA><ELCD>0.17</ELCD></item>")
STANDARD = ("<response><header><result_Code>200</result_Code></header><body><items><item>"
            "<fstd_Crop_Code>04001</fstd_Crop_Code><fstd_Crop_Nm>고추(노지재배)</fstd_Crop_Nm>"
            "<pre_Fert_N>10.3</pre_Fert_N><pre_Fert_P>11.2</pre_Fert_P><pre_Fert_K>9.1</pre_Fert_K>"
            "<post_Fert_N>8.7</post_Fert_N><post_Fert_P>0</post_Fert_P><post_Fert_K>5.8</post_Fert_K>"
            "</item></items></body></response>")


PRESCRIPTION = ("<response><header><result_Code>200</result_Code></header><body><items><item>"
                "<pnu_Code>{pnu}</pnu_Code><addr>주소</addr><crop_Code>{code}</crop_Code>"
                "<crop_Nm>합성고추</crop_Nm><pre_Fert_N>9.1</pre_Fert_N><pre_Fert_P>3.0</pre_Fert_P>"
                "<pre_Fert_K>6.0</pre_Fert_K><post_Fert_N>7.0</post_Fert_N><post_Fert_P>0.0</post_Fert_P>"
                "<post_Fert_K>4.0</post_Fert_K><pre_Compost_Cattl>1500</pre_Compost_Cattl>"
                "<pre_Compost_Pig>330</pre_Compost_Pig><pre_Compost_Chick>255</pre_Compost_Chick>"
                "<pre_Compost_Mix>541</pre_Compost_Mix></item></items></body></response>")


class Soil:
    def __init__(self, exams=None):
        self.exams, self.urls = exams, []

    def open(self, request, timeout):
        self.urls.append(request.full_url)
        query = {k: v[0] for k, v in parse_qs(urlsplit(request.full_url).query).items()}
        if "fstd_Crop_Code" in query:
            return Ctx(STANDARD)
        if "crop_Code" in query:
            return Ctx(PRESCRIPTION.format(pnu=query["PNU_Code"], code=query["crop_Code"]))
        items = self.exams if self.exams is not None else ITEM.format(
            pnu=query["PNU_CD"], year="2024", day="20240401")
        return Ctx(EXAM.format(items))


@pytest.fixture
def client(app_url, monkeypatch):
    monkeypatch.setattr(geocoding, "lookup_address", lambda query, key: [
        geocoding.AddressMatch(LOT, "REGION_ADDR", 35.8, 127.0, 63, 89, PNU, LOT),
        geocoding.AddressMatch("합성 도로명 1", "ROAD_ADDR", 35.8, 127.0, 63, 89, None, None)])
    settings = Settings(_env_file=None, database_url=app_url, kakao_rest_api_key=KAKAO,
                        **{"SoilEnviron_OPENAPI_KEY": SOIL})
    with TestClient(create_app(settings)) as test_client:
        test_client.app.state.soil_opener = Soil()
        yield test_client


def choose_lot(client, fid):
    found = client.post(f"/farms/{fid}/fertilizer/parcel-search", json={"query": LOT}).json()
    assert [item["jibun"] for item in found] == [LOT]  # a road address without a lot is left out
    assert PNU not in json.dumps(found)
    return found[0]["selection_token"]


def test_standard_amounts_are_shown_as_given_and_cached(client):
    fid = farm(client)
    body = client.get(f"/farms/{fid}/fertilizer").json()
    saved = client.patch(f"/farms/{fid}/cultivation", json={"cultivation": "시설재배"})
    assert saved.status_code == 200 and saved.json()["cultivation"] == "시설재배"
    again = client.get(f"/farms/{fid}/fertilizer").json()
    assert body["variant"] == "노지재배" and body["standard"]["crop_name"] == "고추(노지재배)"
    assert body["standard"]["amounts"]["pre_Fert_N"] == "10.3"
    assert body["standard"]["unit"] == "kg/10a"
    assert body["parcel"] is None and body["soil_test"] is None
    assert body["prescription"]["available"] is True  # pepper prescription code is known
    assert again["variant"] == "시설재배"  # follows the farm's saved cultivation
    assert body["variants"] == ["노지재배", "시설재배"]
    refused = client.patch(f"/farms/{fid}/cultivation", json={"cultivation": "밀식재배"})
    assert refused.status_code == 422
    client.patch(f"/farms/{fid}/cultivation", json={"cultivation": "노지재배"})
    calls = [u for u in client.app.state.soil_opener.urls if "fstd_Crop_Code=04001" in u]
    client.get(f"/farms/{fid}/fertilizer")
    assert len([u for u in client.app.state.soil_opener.urls if "fstd_Crop_Code=04001" in u]) == \
        len(calls) == 1  # cached for 30 days


def test_lot_needs_both_confirmations_and_stays_server_side(client, app_url):
    fid = farm(client)
    token = choose_lot(client, fid)
    refused = client.patch(f"/farms/{fid}/fertilizer/parcel",
                         json={"selection_token": token, "is_my_field": True})
    assert refused.status_code == 422
    assert client.post(f"/farms/{fid}/fertilizer/soil-test").status_code == 409
    saved = client.patch(f"/farms/{fid}/fertilizer/parcel", json={
        "selection_token": token, "is_my_field": True, "agree_to_send": True})
    assert saved.status_code == 200 and saved.json()["jibun"] == LOT
    shown = client.get(f"/farms/{fid}/fertilizer").json()
    assert shown["parcel"]["jibun"] == LOT and PNU not in json.dumps(shown)
    other = farm(client)
    stolen = client.patch(f"/farms/{other}/fertilizer/parcel", json={
        "selection_token": token, "is_my_field": True, "agree_to_send": True})
    assert stolen.status_code == 410  # a token belongs to the farm that searched


def test_soil_test_is_fetched_kept_and_forgotten_with_the_lot(client):
    fid = farm(client)
    client.patch(f"/farms/{fid}/fertilizer/parcel", json={
        "selection_token": choose_lot(client, fid), "is_my_field": True, "agree_to_send": True})
    result = client.post(f"/farms/{fid}/fertilizer/soil-test").json()
    assert result["status"] == "found" and result["exams"][0]["ACID"] == "5.9"
    assert "PNU_Cd" not in result["exams"][0] and "PNU_Nm" not in result["exams"][0]
    assert any(f"PNU_CD={PNU}" in url for url in client.app.state.soil_opener.urls)
    assert "serviceKey=synthetic%2Bsoil%3Dkey" in client.app.state.soil_opener.urls[-1]
    assert client.delete(f"/farms/{fid}/fertilizer/parcel").status_code == 204
    engine = client.app.state.engine
    with engine.connect() as connection:
        assert connection.scalar(select(func.count()).select_from(farm_parcels)) == 0
        assert connection.scalar(select(func.count()).select_from(farm_soil_tests)) == 0


def test_a_lot_without_a_soil_test_says_so():
    assert soil_test(SOIL, PNU, Soil(exams="")) == []
    newest = soil_test(SOIL, PNU, Soil(exams=ITEM.format(pnu=PNU, year="2021", day="20210301")
                                       + ITEM.format(pnu=PNU, year="2024", day="20240401")))
    assert [exam["Exam_Day"] for exam in newest] == ["20240401", "20210301"]


def test_prescription_comes_with_the_soil_test_once_the_crop_code_is_known(client, monkeypatch):
    from app import fertilizer

    fid = farm(client)
    client.patch(f"/farms/{fid}/fertilizer/parcel", json={
        "selection_token": choose_lot(client, fid), "is_my_field": True, "agree_to_send": True})
    monkeypatch.setattr(fertilizer, "prescription_code", lambda crop, variant: None)
    unknown = client.post(f"/farms/{fid}/fertilizer/soil-test").json()
    assert unknown["prescription"] is None  # no prescription code: no prescription call
    monkeypatch.setattr(fertilizer, "prescription_code", lambda crop, variant: "09999")
    known = client.post(f"/farms/{fid}/fertilizer/soil-test").json()
    rx = known["prescription"]
    assert rx["crop_code"] == "09999" and rx["amounts"]["pre_Fert_N"] == "9.1"
    assert rx["compost"]["pre_Compost_Mix"] == "541" and rx["unit"] == "kg/10a"
    assert any("getSoilFrtlzrExamInfo" in url and f"PNU_Code={PNU}" in url
               for url in client.app.state.soil_opener.urls)
    pepper = client.post(f"/farms/{fid}/fertilizer/soil-test").json()["prescription"]
    assert pepper["crop_code"] == "09999"  # the patched code is what is sent


def test_pepper_prescription_codes_differ_from_standard_codes():
    from app.fertilizer import crop_variants, prescription_code

    assert crop_variants("고추")["노지재배"] == "04001"
    assert prescription_code("고추", "노지재배") == "04003"
    assert prescription_code("고추", "시설재배") == "04004"
    assert "밀식재배" not in crop_variants("고추")  # 노지·시설 only (user, 2026-12-03)


def test_farm_cultivation_is_chosen_at_registration_and_listed(client):
    created = client.post("/farms", json={"name": "합성 하우스", "cultivation": "시설재배"}).json()
    plain = client.post("/farms", json={"name": "합성 노지"}).json()
    assert created["cultivation"] == "시설재배" and plain["cultivation"] == "노지재배"
    listed = {farm["id"]: farm["cultivation"] for farm in client.get("/farms").json()}
    assert listed[created["id"]] == "시설재배" and listed[plain["id"]] == "노지재배"
    assert client.get(f"/farms/{created['id']}/fertilizer").json()["variant"] == "시설재배"

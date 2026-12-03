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
    ("고추", "합성없는병", "D00000999", DETAIL),
])
def test_fetch_refuses_mismatches(crop, topic, key, body):
    with pytest.raises(LoadError):
        fetch_ncpms(KEY, crop, topic, key, datetime.now(UTC), Opener(body))


class Router:
    """Fake NCPMS: SVC01 pages by startPoint, SVC05 by sickKey."""

    def __init__(self, listing, details, page_size=2):
        self.listing, self.details, self.page_size, self.urls = listing, details, page_size, []

    def open(self, request, timeout):
        from urllib.parse import parse_qs, urlsplit

        self.urls.append(request.full_url)
        query = {k: v[0] for k, v in parse_qs(urlsplit(request.full_url).query,
                                                keep_blank_values=True).items()}
        if query["serviceCode"] == "SVC01":
            start = int(query["startPoint"]) - 1
            body = {"service": {"list": self.listing[start:start + self.page_size]}}
        else:
            body = self.details.get(query["sickKey"], {"service": {}})
        return _Ctx(io.BytesIO(json.dumps(body, ensure_ascii=False).encode()))


def _detail(name, key):
    return {"service": {"cropName": "고추", "sickNameKor": name, "sickKey": key,
                        "symptoms": f"합성 {name} 증상", "preventionMethod": "합성 방제",
                        "chemicalPrvnbeMth": "옮기지 않는 칸"}}


LISTING = [
    {"cropName": "고추", "sickNameKor": "탄저병", "sickKey": "D00000001"},
    {"cropName": "고추냉이", "sickNameKor": "탄저병", "sickKey": "D00000002"},
    {"cropName": "고추", "sickNameKor": "합성없는병", "sickKey": "D00000003"},
    {"cropName": "고추", "sickNameKor": "역병", "sickKey": "D00000004"},
]


def test_catalog_pages_and_keeps_only_the_exact_crop():
    from app.knowledge.official_passages import ncpms_catalog

    opener = Router(LISTING, {}, page_size=2)
    rows = ncpms_catalog(KEY, "고추", opener, page_size=2)
    assert [row["sickKey"] for row in rows] == ["D00000001", "D00000003", "D00000004"]
    assert len(opener.urls) == 3 and all("SVC01" in url for url in opener.urls)


def test_crop_fetch_writes_catalog_and_files_without_overwrite(tmp_path):
    from app.knowledge.official_passages import Manifest, fetch_ncpms_crop, read_manifest

    details = {"D00000001": _detail("탄저병", "D00000001"),
               "D00000003": _detail("합성없는병", "D00000003"),
               "D00000004": _detail("탄저병", "D00000004")}  # wrong disease name: refused
    kept = tmp_path / "ncpms-pepper-D00000001.json"
    kept.write_text("이전 파일", encoding="utf-8")
    opener = Router(LISTING, details, page_size=50)
    result = fetch_ncpms_crop(KEY, "고추", tmp_path, datetime(2026, 12, 2, tzinfo=UTC), opener,
                              sleep=lambda _: None)
    status = {item["sickKey"]: item["status"] for item in result["diseases"]}
    assert status == {"D00000001": "exists", "D00000003": "saved", "D00000004": "error"}
    assert kept.read_text(encoding="utf-8") == "이전 파일"
    path = tmp_path / "ncpms-pepper-D00000003.json"
    saved = Manifest.model_validate_json(path.read_text(encoding="utf-8"))
    with pytest.raises(LoadError):  # loading still needs the disease in scopes.py
        read_manifest(path)
    assert saved.source.topic == "합성없는병" and saved.source.crop == "고추"
    assert all("옮기지 않는" not in p.text for p in saved.passages)
    item = next(i for i in result["diseases"] if i["sickKey"] == "D00000003")
    assert "chemicalPrvnbeMth" in item["detail_fields"]
    catalog = json.loads((tmp_path / "ncpms-catalog-pepper.json").read_text(encoding="utf-8"))
    assert catalog["format"] == "fields-clue-ncpms-catalog/1" and len(catalog["diseases"]) == 3
    assert KEY not in json.dumps(catalog, ensure_ascii=False)


def test_crop_fetch_refuses_an_empty_catalog(tmp_path):
    from app.knowledge.official_passages import fetch_ncpms_crop

    with pytest.raises(LoadError):
        fetch_ncpms_crop(KEY, "고추", tmp_path, datetime.now(UTC), Router([], {}),
                         sleep=lambda _: None)


class Failing:
    def __init__(self, error):
        self.error = error

    def open(self, request, timeout):
        raise self.error


@pytest.mark.parametrize("error, words", [
    ("cert", "인증서 확인 실패"), ("redirect", "HTTP 302"), ("refused", "연결 거부"),
    ("timeout", "시간 초과"),
])
def test_https_failures_say_why_without_the_key(error, words):
    import ssl
    from urllib.error import HTTPError, URLError

    errors = {
        "cert": URLError(ssl.SSLCertVerificationError("unable to get local issuer certificate")),
        "redirect": HTTPError(f"https://ncpms.rda.go.kr/x?apiKey={KEY}", 302, "Found", {}, None),
        "refused": URLError(ConnectionRefusedError()),
        "timeout": TimeoutError("timed out"),
    }
    with pytest.raises(LoadError) as caught:
        search_ncpms(KEY, "고추", "", Failing(errors[error]))
    assert words in str(caught.value) and KEY not in str(caught.value)


def test_check_tries_header_and_query_shapes_without_printing_the_key():
    from urllib.error import HTTPError

    from app.knowledge.official_passages import CHECK_HEADERS, ncpms_check

    class ByAgent:
        def open(self, request, timeout):
            if request.get_header("User-agent", "").startswith("curl"):
                body = {"service": {"list": [{"cropName": "고추", "sickKey": "D00000001"}]}}
                return _Ctx(io.BytesIO(json.dumps(body).encode()))
            raise HTTPError(request.full_url, 404, "Not Found", {}, None)

    results = ncpms_check(KEY, "고추", ByAgent())
    assert len(results) == len(CHECK_HEADERS) * 3
    assert {r["ok"] for r in results if r["headers"].startswith("curl")} == {True}
    assert all(r["error"] == "HTTP 404" for r in results if not r["ok"])
    assert KEY not in json.dumps(results, ensure_ascii=False)


def test_requests_carry_no_accept_json_header():
    # NCPMS returns 404 to "Accept: application/json" (operator PC check, 2026-12-02).
    seen = []

    class Recording(Opener):
        def open(self, request, timeout):
            seen.append(request.get_header("Accept"))
            return super().open(request, timeout)

    search_ncpms(KEY, "고추", "역병", Recording({"service": {"list": []}}))
    assert seen == [None]


def test_a_disease_without_the_three_fields_names_the_fields_it_has(tmp_path):
    from app.knowledge.official_passages import fetch_ncpms_crop

    listing = [{"cropName": "고추", "sickNameKor": "합성바이러스", "sickKey": "D00000009"}]
    details = {"D00000009": {"service": {"cropName": "고추", "sickNameKor": "합성바이러스",
                                         "sickKey": "D00000009", "virusImgList": ["a"],
                                         "etc": "합성 기타 설명"}}}
    result = fetch_ncpms_crop(KEY, "고추", tmp_path, datetime(2026, 12, 2, tzinfo=UTC),
                              Router(listing, details), sleep=lambda _: None)
    item = result["diseases"][0]
    assert item["status"] == "error" and "etc" in item["error"] and "virusImgList" in item["error"]

"""D4 conversion, comparison topics, retiring sources, and the curated files in data/official.

The D4 tests use a synthetic CSV with the real header. The curated files are checked as data.
`FIELDS_CLUE_DATA_DIR` (a local folder with the original files, never committed) turns on one
extra test that rebuilds the curated files from the originals.
"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from test_checklists import farm
from test_official_passages import manifest
from test_records import connect

from app.database import database_engine
from app.knowledge.official_passages import (
    D4_HEADER,
    LoadError,
    from_d4_file,
    from_ncpms_file,
    load,
    main,
    read_manifest,
    retire,
    search_references,
    summary,
)
from app.knowledge.scopes import comparisons_for, find_scope, scopes_for_crop

NOW = datetime(2026, 11, 22, 3, tzinfo=UTC)
OFFICIAL = Path(__file__).resolve().parents[1] / "data" / "official"
ROWS = [
    ["1", "탄저병", "합성 고추 과실에 둥근 반점이 생긴다고 적은 시험 문장", "7~9월", "2014-05-26"],
    ["2", "탄저병", "합성 시금치 잎 반점 시험 문장(다른 작물)", "봄", "2014-09-04"],
    ["3", "역병", "합성 고추 줄기&nbsp;밑동이 무른다고 적은 시험 문장", "6~8월", "2014-07-15"],
    ["4", "잎마름병(역병)", "합성 다른 작물 역병 시험 문장", "6~9월", "2014-10-15"],
    ["5", "역병", "합성 고추 두 번째 역병 시험 문장", ".", "2014-05-26"],
]


def d4_csv(tmp_path, rows=ROWS, header=D4_HEADER, encoding="utf-8-sig"):
    import csv

    path = tmp_path / "d4.csv"
    with path.open("w", encoding=encoding, newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(header)
        writer.writerows(rows)
    return path


def test_scope_registry_keeps_blight_as_comparison_only():
    anthracnose = find_scope("고추", "탄저병")
    assert [s.topic for s in scopes_for_crop("고추")] == ["탄저병", "역병"]
    assert [s.topic for s in comparisons_for(anthracnose)] == ["역병"]
    assert find_scope("고추", "역병").role == "comparison"


def test_d4_keeps_only_rows_that_name_the_crop(tmp_path):
    built, skipped = from_d4_file(d4_csv(tmp_path), "고추", "탄저병")
    assert skipped == 1  # spinach row left out although the disease name matches
    assert [p.locator for p in built.passages] == [
        "D4 정렬번호 1 · 탄저병 · 등록일자 2014-05-26 · 특징",
        "D4 정렬번호 1 · 탄저병 · 등록일자 2014-05-26 · 발생시기 내용",
    ]
    assert built.source.license_status == "confirmed"
    assert built.source.collected_at is None
    assert built.source.source_date == "파일 기준일 2023-09-11 · 행 등록일 2014-05-26~2014-05-26"

    blight, skipped = from_d4_file(d4_csv(tmp_path), "고추", "역병")
    assert skipped == 1
    texts = [p.text for p in blight.passages]
    assert "합성 고추 줄기 밑동이 무른다고 적은 시험 문장" in texts  # &nbsp; cleaned
    assert "발생시기: ." not in texts  # placeholder period skipped
    assert blight.source.id.startswith("D4-15122567-phytophthora-blight-")


def test_d4_rejects_wrong_files_and_scopes(tmp_path):
    with pytest.raises(LoadError, match="열 구성"):
        from_d4_file(d4_csv(tmp_path, header=["a", "b"]), "고추", "탄저병")
    with pytest.raises(LoadError, match="분석 범위"):
        from_d4_file(d4_csv(tmp_path), "고추", "흰가루병")
    with pytest.raises(LoadError, match="행이 없습니다"):
        from_d4_file(d4_csv(tmp_path, rows=ROWS[1:2]), "고추", "탄저병")
    cp949 = d4_csv(tmp_path, encoding="cp949")
    assert from_d4_file(cp949, "고추", "탄저병")[1] == 1


def test_comparison_text_is_labelled_and_ranked_after_the_analysed_disease(app_url, tmp_path):
    engine = database_engine(app_url)
    load(engine, manifest(), now=NOW)
    load(engine, from_d4_file(d4_csv(tmp_path), "고추", "역병")[0], now=NOW)
    with connect(app_url) as client:
        fid = farm(client)
        body = client.get(f"/farms/{fid}/ask", params={"q": "고추 과실 줄기 반점은?"}).json()
    titles = [item["title"] for item in body["evidence"]]
    assert titles[0] == "합성 공식 원문 시험 문서"
    assert any(title.startswith("비교 대상 · 역병 · ") for title in titles)
    first_comparison = next(i for i, t in enumerate(titles) if t.startswith("비교 대상"))
    assert all(not t.startswith("비교 대상") for t in titles[:first_comparison])


def test_retired_sources_leave_search_but_stay_listed(app_url):
    engine = database_engine(app_url)
    load(engine, manifest(), now=NOW)
    with engine.connect() as connection:
        assert search_references(connection, "")["status"] == "found"
    assert retire(engine, "SYN-OFFICIAL-1", "합성 대체 사유", now=NOW)["status"] == "retired"
    assert retire(engine, "SYN-OFFICIAL-1", "합성 대체 사유")["status"] == "already_retired"
    with engine.connect() as connection:
        assert search_references(connection, "")["status"] == "empty"
        listed = summary(connection)
    assert listed[0]["retired_at"].startswith("2026-11-22T03:00")
    with pytest.raises(LoadError, match="찾지 못했습니다"):
        retire(engine, "NO-SUCH", "사유")
    with pytest.raises(LoadError, match="사유"):
        retire(engine, "SYN-OFFICIAL-1", " ")
    # Identical content still cannot come back under a new ID.
    with pytest.raises(LoadError, match="이미"):
        load(engine, manifest(source={"id": "SYN-OFFICIAL-AGAIN"}), now=NOW)


def test_cli_retire(app_url, capsys):
    load(database_engine(app_url), manifest(), now=NOW)
    assert main(["retire", "SYN-OFFICIAL-1", "--reason", "합성 시험"]) == 0
    assert '"retired"' in capsys.readouterr().out
    with pytest.raises(SystemExit):
        main(["retire", "SYN-OFFICIAL-1"])  # a reason is required


@pytest.mark.parametrize("path", sorted(OFFICIAL.glob("*.json")), ids=lambda p: p.name)
def test_curated_files_are_valid_scoped_and_licensed(path, app_url):
    curated = read_manifest(path)
    assert find_scope(curated.source.crop, curated.source.topic) is not None
    assert curated.source.license_status == "confirmed"
    assert curated.source.url.scheme == "https"
    text = path.read_text(encoding="utf-8")
    for forbidden in ("serviceKey", "apiKey", "imageFileName", "<br"):
        assert forbidden not in text
    assert load(database_engine(app_url), curated, now=NOW)["status"] == "loaded"


def test_curated_set_is_the_expected_four_sources():
    names = sorted(path.name for path in OFFICIAL.glob("*.json"))
    assert names == [
        "d4-pepper-anthracnose.json",
        "d4-pepper-phytophthora-blight.json",
        "ncpms-pepper-anthracnose.json",
        "ncpms-pepper-phytophthora-blight.json",
    ]
    ncpms = json.loads((OFFICIAL / "ncpms-pepper-anthracnose.json").read_text(encoding="utf-8"))
    assert len(ncpms["passages"]) == 12
    assert any("방제방법" in p["locator"] for p in ncpms["passages"])


DATA = os.environ.get("FIELDS_CLUE_DATA_DIR")


@pytest.mark.skipif(not DATA, reason="FIELDS_CLUE_DATA_DIR not set (original files stay local)")
def test_curated_files_rebuild_from_the_local_originals():
    base = Path(DATA)
    ncpms = from_ncpms_file(base / "ncpms-pepper-anthracnose-detail.json")
    stored = read_manifest(OFFICIAL / "ncpms-pepper-anthracnose.json")
    assert [(p.locator, p.text) for p in ncpms.passages] == [
        (p.locator, p.text) for p in stored.passages
    ]
    d4 = base / "농림수산식품교육문화정보원_병해충 정보_20230911.csv"
    for topic, name in (("탄저병", "d4-pepper-anthracnose.json"),
                        ("역병", "d4-pepper-phytophthora-blight.json")):
        built, _ = from_d4_file(d4, "고추", topic)
        stored = read_manifest(OFFICIAL / name)
        assert built.model_dump(mode="json") == stored.model_dump(mode="json")

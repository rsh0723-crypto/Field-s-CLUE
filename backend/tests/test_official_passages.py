"""Official reference passages: synthetic text only, real text is loaded by operators."""

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, insert, select
from test_checklists import farm
from test_checklists import sources as checklist_sources
from test_demo_access import settings
from test_records import connect

from app.agent import tools
from app.database import database_engine
from app.demo_fixture import FARM_ID, create_fixture
from app.knowledge.actions import get_reviewed_actions
from app.knowledge.models import entities, passages, reference_sources, relations, sources
from app.knowledge.official_passages import (
    EMPTY,
    NOT_FOUND,
    LoadError,
    Manifest,
    from_checklist,
    from_ncpms_file,
    load,
    main,
    search_references,
)
from app.main import create_app
from app.models import Base, ChecklistTask

NOW = datetime(2026, 11, 21, 3, tzinfo=UTC)


def manifest(**overrides):
    source = {
        "id": "SYN-OFFICIAL-1",
        "title": "합성 공식 원문 시험 문서",
        "url": "https://agri.test.kr/guide/1",
        "publisher": "합성 시험 기관",
        "license": "합성 시험용 이용 조건",
        "license_status": "unconfirmed",
        "crop": "고추",
        "topic": "탄저병",
        "acquisition": "saved_copy",
        "acquisition_note": "시험용 합성 원문",
        "collected_at": None,
        "source_date": None,
    } | overrides.pop("source", {})
    body = {
        "format": "fields-clue-official-passages/1",
        "source": source,
        "passages": overrides.pop(
            "passages",
            [
                {"locator": "증상 · 문단 1", "text": "합성 과실 표면 관찰 문단"},
                {"locator": "방제 · 문단 1", "text": "합성 잔재물 정리 문단 과실"},
            ],
        ),
    }
    return Manifest.model_validate(body | overrides)


def counts(engine):
    with engine.connect() as connection:
        return {
            table.name: connection.scalar(select(func.count()).select_from(table))
            for table in Base.metadata.sorted_tables
        }


def test_load_preserves_source_metadata_and_unknown_dates(app_url):
    engine = database_engine(app_url)
    assert load(engine, manifest(), now=NOW) == {
        "status": "loaded", "source_id": "SYN-OFFICIAL-1", "passages": 2,
    }
    with engine.connect() as connection:
        stored = connection.execute(select(reference_sources)).mappings().one()
        assert stored["collected_at"] is None and stored["source_date"] is None
        assert connection.scalar(select(sources.c.published_at)) is None
        rows = connection.execute(
            select(passages.c.id, passages.c.ordinal, passages.c.locator).order_by(
                passages.c.ordinal
            )
        ).all()
        assert [tuple(row) for row in rows] == [
            ("SYN-OFFICIAL-1-P001", 1, "증상 · 문단 1"),
            ("SYN-OFFICIAL-1-P002", 2, "방제 · 문단 1"),
        ]
        result = search_references(connection, "")
    assert result["status"] == "found" and result["reviewed"] is False
    first = result["results"][0]
    assert first["source"]["collected_at"] is None
    assert first["source"]["source_date"] is None
    assert first["source"]["url"] == "https://agri.test.kr/guide/1"
    assert first["source"]["browsable"] is True
    assert first["source"]["loaded_at"].startswith("2026-11-21T03:00")
    assert first["locator"] == "증상 · 문단 1"


def test_known_collection_time_is_kept(app_url):
    engine = database_engine(app_url)
    when = "2026-10-01T09:00:00+09:00"
    load(engine, manifest(source={"collected_at": when, "source_date": "2024-05-01 수정"}),
         now=NOW)
    with engine.connect() as connection:
        source = search_references(connection, "")["results"][0]["source"]
    assert datetime.fromisoformat(source["collected_at"]) == datetime.fromisoformat(when)
    assert source["source_date"] == "2024-05-01 수정"
    again = manifest(source={"collected_at": when, "source_date": "2024-05-01 수정"})
    assert load(engine, again, now=NOW)["status"] == "unchanged"


def test_reload_is_idempotent_and_conflicts_never_overwrite(app_url):
    engine = database_engine(app_url)
    load(engine, manifest(), now=NOW)
    before = counts(engine)
    assert load(engine, manifest(), now=NOW)["status"] == "unchanged"
    assert counts(engine) == before

    changed = manifest(passages=[{"locator": "증상 · 문단 1", "text": "바뀐 합성 문단"}])
    with pytest.raises(LoadError, match="새 ID"):
        load(engine, changed, now=NOW)
    with pytest.raises(LoadError, match="새 ID"):
        load(engine, manifest(source={"license_status": "confirmed"}), now=NOW)
    with pytest.raises(LoadError, match="이미 'SYN-OFFICIAL-1'"):
        load(engine, manifest(source={"id": "SYN-OFFICIAL-COPY"}), now=NOW)
    assert counts(engine) == before
    with engine.connect() as connection:
        texts = connection.scalars(select(passages.c.text).order_by(passages.c.id)).all()
    assert texts == ["합성 과실 표면 관찰 문단", "합성 잔재물 정리 문단 과실"]

    assert load(engine, changed.model_copy(
        update={"source": changed.source.model_copy(update={"id": "SYN-OFFICIAL-1_v2"})}
    ), now=NOW)["status"] == "loaded"


def test_existing_non_reference_source_id_is_not_taken_over(app_url):
    engine = database_engine(app_url)
    with engine.begin() as connection:
        connection.execute(insert(sources).values(
            id="SYN-OFFICIAL-1", title="감별표 출처", url="https://agri.test.kr/x",
            publisher="합성", collected_at=NOW, license="합성",
        ))
    with pytest.raises(LoadError, match="새 ID"):
        load(engine, manifest(), now=NOW)


@pytest.mark.parametrize(
    "source, message",
    [
        ({"url": "https://example.invalid/a"}, "합성"),
        ({"url": "https://sub.example.com/a"}, "합성"),
        ({"url": "https://agri.test.kr/a?serviceKey=abc"}, "키"),
        ({"url": "https://user:pw@agri.test.kr/a"}, "인증정보"),
        ({"collected_at": "2999-01-01T00:00:00+00:00"}, "미래"),
    ],
)
def test_invalid_sources_are_rejected(app_url, source, message):
    engine = database_engine(app_url)
    with pytest.raises(LoadError, match=message):
        load(engine, manifest(source=source), now=NOW)
    assert counts(engine)["kb_sources"] == 0


def test_manifest_contract_rejects_blank_license_wrong_scope_and_naive_time(tmp_path):
    for override in ({"license": ""}, {"collected_at": "2026-10-01T09:00:00"}):
        with pytest.raises(ValueError):
            manifest(source=override)
    # Crops and diseases outside the enabled scopes are refused until scopes.py enables them.
    for override in ({"crop": "토마토"}, {"topic": "합성없는병"}):
        with pytest.raises(LoadError, match="분석 범위"):
            load(None, manifest(source=override))
    duplicate = [{"locator": "같은 위치", "text": "가"}, {"locator": "같은 위치", "text": "나"}]
    with pytest.raises(LoadError, match="중복"):
        load(None, manifest(passages=duplicate))


def test_search_ranks_tokens_and_reports_missing_evidence(app_url):
    engine = database_engine(app_url)
    with engine.connect() as connection:
        empty = search_references(connection, "과실")
    assert empty["status"] == "empty" and empty["message"] == EMPTY and empty["results"] == []
    load(engine, manifest(), now=NOW)
    with engine.connect() as connection:
        ranked = search_references(connection, "잔재물 과실")
        none = search_references(connection, "존재하지않는단어")
        single = search_references(connection, "가")
    assert [item["passage_id"] for item in ranked["results"]] == [
        "SYN-OFFICIAL-1-P002", "SYN-OFFICIAL-1-P001",
    ]
    assert [item["score"] for item in ranked["results"]] == [2, 1]
    assert none["status"] == "not_found" and none["message"] == NOT_FOUND
    assert none["results"] == []
    assert single["status"] == "found"  # one-letter terms are ignored, not matched blindly


def test_reference_text_stays_out_of_decision_paths(app_url):
    engine = database_engine(app_url)
    load(engine, manifest(), now=NOW)
    with engine.begin() as connection:
        for entity_id, kind in (("CROP_R", "crop"), ("CAND_R", "candidate"),
                                ("CLUE_R", "clue"), ("ACT_R", "action")):
            connection.execute(insert(entities).values(
                id=entity_id, kind=kind, label=entity_id, description="", version=1))
        for relation_id, relation, target, polarity in (
            ("REL_CLUE", "has_clue", "CLUE_R", "support"),
            ("REL_ACT", "treated_by", "ACT_R", None),
        ):
            connection.execute(insert(relations).values(
                id=relation_id, subject_id="CAND_R", relation=relation, object_id=target,
                polarity=polarity, scope_crop_id="CROP_R", passage_id="SYN-OFFICIAL-1-P001",
                review_status="draft", version=1,
            ))
        # Loading an official source does not review its relations.
        assert tools.search_sources(connection, "", "CROP_R", "CAND_R") == []
        assert get_reviewed_actions(connection, "CAND_R").actions == ()
        assert tools.reviewed_clue_ids(connection, "CROP_R") == set()
        assert connection.scalar(
            select(func.count()).where(relations.c.review_status == "reviewed")
        ) == 0


def test_synthetic_fixture_text_is_never_listed_or_reused(app_url):
    engine = database_engine(app_url)
    create_fixture(engine, now=NOW)
    with engine.connect() as connection:
        assert search_references(connection, "")["status"] == "empty"
        assert search_references(connection, "시연")["status"] == "empty"
        synthetic = connection.scalar(select(sources.c.id))
    with pytest.raises(LoadError, match="합성 데모"):
        load(engine, manifest(source={"id": synthetic}), now=NOW)
    with pytest.raises(LoadError, match="합성 데모"):
        from_checklist(engine, FARM_ID)
    load(engine, manifest(), now=NOW)
    with engine.connect() as connection:
        listed = {item["source"]["id"] for item in search_references(connection, "")["results"]}
    assert listed == {"SYN-OFFICIAL-1"}


def test_extract_from_saved_checklist_keeps_farm_and_responses(app_url):
    engine = database_engine(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        doc = client.post(f"/farms/{fid}/checklists/import", json=checklist_sources()).json()
        task = doc["items"][0]
        client.patch(f"/farms/{fid}/checklists/tasks/{task['id']}/status",
                     json={"status": "done", "version": 1})
    before = counts(engine)
    extracted = from_checklist(engine, fid)
    assert extracted.source.acquisition == "saved_copy"
    assert extracted.source.collected_at is None and extracted.source.source_date is None
    assert extracted.source.license_status == "unconfirmed"
    assert extracted.source.url.host == "ncpms.rda.go.kr"
    assert [(item.locator, item.text) for item in extracted.passages] == [
        ("SVC05 sickKey D00000195 · 증상(symptoms) · 문단 1", "합성 증상"),
        ("SVC05 sickKey D00000195 · 증상(symptoms) · 문단 2", "확인"),
        ("SVC05 sickKey D00000195 · 발생생태(developmentCondition) · 문단 1", "합성 근거"),
    ]
    assert counts(engine) == before  # extraction is read-only
    assert load(engine, extracted, now=NOW)["status"] == "loaded"
    with engine.connect() as connection:
        shown = search_references(connection, "")["results"][0]["source"]
    assert shown["url"] == "https://ncpms.rda.go.kr/npmsAPI/service"
    assert shown["browsable"] is False  # API endpoint: shown as text, not a link
    again = from_checklist(engine, fid)
    assert again.source.id == extracted.source.id
    assert load(engine, again, now=NOW)["status"] == "unchanged"
    with engine.connect() as connection:
        status = connection.scalar(select(ChecklistTask.status).where(
            ChecklistTask.id == task["id"]))
    assert status == "done"
    with pytest.raises(LoadError, match="점검표가 없"):
        from_checklist(engine, "00000000-0000-0000-0000-000000000000")


def test_ncpms_file_keeps_descriptive_fields_only(tmp_path):
    path = tmp_path / "ncpms.json"
    path.write_text(json.dumps({"service": {
        "cropName": "고추", "sickNameKor": "탄저병", "sickKey": "D00000195",
        "symptoms": "합성 증상 문단", "developmentCondition": "합성 발생 문단",
        "preventionMethod": "합성 방제 1<br>합성 방제 2",
        "chemicalPrvnbeMth": "합성 약제 문단", "imageList": "https://img.test.kr/a.jpg",
    }}, ensure_ascii=False), encoding="utf-8")
    extracted = from_ncpms_file(path)
    texts = [item.text for item in extracted.passages]
    assert texts == ["합성 증상 문단", "합성 발생 문단", "합성 방제 1", "합성 방제 2"]
    assert "방제방법(preventionMethod)" in extracted.passages[2].locator
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"service": {"cropName": "고추", "sickNameKor": "역병"}}),
                     encoding="utf-8")
    with pytest.raises(LoadError):
        from_ncpms_file(other)


def test_cli_round_trip_and_no_overwrite(app_url, tmp_path, capsys):
    engine = database_engine(app_url)
    with connect(app_url) as client:
        fid = farm(client)
        client.post(f"/farms/{fid}/checklists/import", json=checklist_sources())
    out = tmp_path / "ncpms-manifest.json"
    assert main(["extract-checklist", "--farm-id", fid, "--out", str(out)]) == 0
    assert main(["extract-checklist", "--farm-id", fid, "--out", str(out)]) == 1
    assert main(["load", str(out)]) == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])["status"] == "loaded"
    assert main(["load", str(out)]) == 0
    assert '"unchanged"' in capsys.readouterr().out
    assert main(["list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert listed[0]["passages"] == 3 and listed[0]["collected_at"] is None
    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    assert main(["load", str(bad)]) == 1
    assert main(["load", str(Path(tmp_path / "missing.json"))]) == 1
    engine.dispose()


def test_route_is_read_only_for_reviewers_and_reports_states(app_url):
    with TestClient(create_app(settings(app_url, demo_public_review_enabled=True))) as client:
        assert client.get("/knowledge/references").status_code == 401
        token = client.post("/auth/review").json()["access_token"]
        headers = {"Authorization": "Bearer " + token}
        assert client.get("/knowledge/references", headers=headers).json()["status"] == "empty"
        load(client.app.state.engine, manifest(), now=NOW)
        found = client.get("/knowledge/references", params={"q": "잔재물"}, headers=headers)
        assert found.status_code == 200
        body = found.json()
        assert body["status"] == "found" and body["kind"] == "official_reference"
        assert body["reviewed"] is False and "검토 전" in body["notice"]
        assert body["pesticide_lookup_url"].startswith("https://psis.rda.go.kr/")
        missing = client.get("/knowledge/references", params={"q": "없는단어"}, headers=headers)
        assert missing.json()["status"] == "not_found"
        assert client.post("/knowledge/references", headers=headers).status_code == 403
        too_long = client.get("/knowledge/references", params={"q": "가" * 201}, headers=headers)
        assert too_long.status_code == 422


def test_upgrade_from_fixture_revision_keeps_existing_knowledge(tmp_path, monkeypatch):
    from alembic import command
    from alembic.config import Config

    url = f"sqlite:///{tmp_path / 'upgrade.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0010_demo_fixture")
    engine = database_engine(url)
    with engine.begin() as connection:
        connection.execute(insert(sources).values(
            id="SRC_OLD", title="기존", url="https://agri.test.kr/old", publisher="합성",
            collected_at=NOW, license="합성"))
        connection.execute(insert(passages).values(
            id="PASS_OLD", source_id="SRC_OLD", ordinal=1, text="기존 문단", locator="1"))
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with engine.connect() as connection:
        assert connection.scalar(select(passages.c.text)) == "기존 문단"
        assert connection.scalar(select(func.count()).select_from(reference_sources)) == 0
        # Pre-existing sources are not relabelled as official references.
        assert search_references(connection, "")["status"] == "empty"
    engine.dispose()

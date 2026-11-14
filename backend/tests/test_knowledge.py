from datetime import datetime
from pathlib import Path
from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from test_checklists import farm, sources
from test_records import connect

from app.knowledge_search import plain, split_sections


def guideline(text=None):
    return {
        "kind": "guideline",
        "title": "합성 고추 탄저병 지침",
        "source_url": "https://www.rda.go.kr/synthetic-test",
        "publisher": "합성 검증용 기관",
        "rights_note": "합성 문서이며 실제 지침이 아님",
        "confirmed_rights": True,
        "confirmed_scope": True,
        "content": text
        or (
            "고추 탄저병 합성 지침\n\n"
            "예방을 위해 합성 배수로를 확인한다. 빗물이 튀는 상황을 점검한다.\n\n"
            "증상은 합성 과실의 움푹한 반점으로 설명한다."
        ),
    }


def ncpms():
    return {
        "kind": "ncpms_detail",
        "title": "합성 NCPMS 고추 탄저병",
        "source_url": "https://ncpms.rda.go.kr/",
        "publisher": "합성 NCPMS 테스트",
        "rights_note": "합성 테스트 문서",
        "confirmed_rights": True,
        "confirmed_scope": True,
        "ncpms": {
            "service": {
                "cropName": "고추",
                "sickNameKor": "탄저병",
                "symptoms": "합성 과실에 반점이 발생한다.<br/>병징을 확인한다.",
                "developmentCondition": "합성 문서: 장마기에 비와 빗물로 전파된다.",
                "preventionMethod": "합성 예방 문단: 병든 과실을 확인한다.",
                "chemicalPrvnbeMth": "",
                "apiKey": "do-not-store-this-fixture",
            }
        },
    }


def test_import_search_citations_restart_and_revision(app_url):
    with connect(app_url) as client:
        assert (
            client.post("/knowledge/search", json={"query": "예방"}).json()["status"]
            == "empty_corpus"
        )
        first = client.post("/knowledge/documents", json=guideline())
        assert first.status_code == 200, first.text
        first = first.json()
        assert first["passage_count"] == 3
        assert client.post("/knowledge/documents", json=guideline()).json()["id"] == first["id"]
        result = client.post("/knowledge/search", json={"query": "고추 탄저병 예방 방법"}).json()
        assert result["status"] == "found" and result["generated_answer"] is False
        passage = result["hits"][0]
        assert "배수로" in passage["text"]
        assert passage["document"]["source_url"] == first["source_url"]
        old_id = passage["passage_id"]
        new = guideline("고추 탄저병 새 합성 지침\n\n예방을 위해 윤작을 확인한다.")
        newer = client.post("/knowledge/documents", json=new).json()
        assert newer["id"] != first["id"]
        assert len(client.get("/knowledge/documents").json()) == 1
        old = client.get(f"/knowledge/passages/{old_id}").json()
        assert old["document"]["active"] is False and old["text"] == passage["text"]
        # Reimporting an old revision must not reactivate it.
        assert client.post("/knowledge/documents", json=guideline()).json()["active"] is False
        assert (
            client.post("/knowledge/search", json={"query": "배수로"}).json()["status"]
            == "not_found"
        )
        assert client.post("/knowledge/search", json={"query": "윤작"}).json()["status"] == "found"
        assert client.get(f"/knowledge/passages/{uuid4()}").status_code == 404
    with connect(app_url) as restarted:
        assert (
            restarted.post("/knowledge/search", json={"query": "윤작"}).json()["status"] == "found"
        )


@pytest.mark.parametrize(
    ("query", "section"),
    [
        ("고추 탄저병 증상", "증상"),
        ("증상은 어떤가요", "증상"),
        ("가벼운 증상", "증상"),
        ("과실 반점", "증상"),
        ("비가 오면 어떻게 퍼지나요", "발생생태"),
        ("장마", "발생생태"),
        ("예방 방법", "방제방법"),
        ("예방법은", "방제방법"),
        ("방제방법", "방제방법"),
    ],
)
def test_retrieval_evaluation_queries(app_url, query, section):
    with connect(app_url) as client:
        assert client.post("/knowledge/documents", json=ncpms()).status_code == 200
        response = client.post("/knowledge/search", json={"query": query}).json()
        assert response["status"] == "found"
        assert response["hits"][0]["section"] == section
        assert "do-not-store-this-fixture" not in str(response)


@pytest.mark.parametrize(
    ("query", "status"),
    [
        ("자전거 타이어 교체", "not_found"),
        ("코로나 백신", "not_found"),
        ("질소 비료", "not_found"),
        ("고추 탄저병", "needs_query"),
        ("사과 탄저병 증상", "out_of_scope"),
        ("벼 도열병", "out_of_scope"),
        ("탄저병과 역병 차이", "out_of_scope"),
    ],
)
def test_no_fabricated_or_wrong_scope_results(app_url, query, status):
    with connect(app_url) as client:
        client.post("/knowledge/documents", json=ncpms())
        response = client.post("/knowledge/search", json={"query": query}).json()
        assert response["status"] == status and response["hits"] == []


def test_bootstrap_existing_evidence_and_full_document_upgrade(app_url):
    with connect(app_url) as client:
        fid = farm(client)
        path = f"/farms/{fid}/checklists"
        assert (
            client.post(
                "/knowledge/from-checklist", json={"farm_id": fid, "confirmed_rights": True}
            ).status_code
            == 409
        )
        previous = client.post(path + "/import", json=sources()).json()
        basic = client.post(
            "/knowledge/from-checklist", json={"farm_id": fid, "confirmed_rights": True}
        ).json()
        assert basic["passage_count"] == 2
        assert client.get(path + "/latest").json()["id"] == previous["id"]
        assert (
            client.post("/knowledge/search", json={"query": "방제"}).json()["status"] == "not_found"
        )
        full = client.post("/knowledge/documents", json=ncpms()).json()
        assert full["id"] != basic["id"]
        assert len(client.get("/knowledge/documents").json()) == 1
        # Reuse cannot downgrade a full JSON import to only two checklist fields.
        reused = client.post(
            "/knowledge/from-checklist", json={"farm_id": fid, "confirmed_rights": True}
        ).json()
        assert reused["id"] == full["id"]
        assert client.post("/knowledge/search", json={"query": "방제"}).json()["status"] == "found"


@pytest.mark.parametrize(
    "case",
    [
        "url",
        "http",
        "credentials",
        "querykey",
        "fragmentkey",
        "rights",
        "scope",
        "crop",
        "empty",
        "wrong_ncpms",
        "future",
        "port",
        "scripts_only",
    ],
)
def test_bad_import_is_rejected_without_mutation(app_url, case):
    data = guideline()
    if case == "url":
        data["source_url"] = "https://attacker.example/"
    elif case == "http":
        data["source_url"] = "http://www.rda.go.kr/"
    elif case == "credentials":
        data["source_url"] = "https://user:pass@www.rda.go.kr/"
    elif case == "querykey":
        data["source_url"] = "https://www.rda.go.kr/?apiKey=do-not-store"
    elif case == "fragmentkey":
        data["source_url"] = "https://www.rda.go.kr/#token=do-not-store"
    elif case == "rights":
        data["confirmed_rights"] = False
    elif case == "scope":
        data["confirmed_scope"] = False
    elif case == "crop":
        data["crop"] = "사과"
    elif case == "empty":
        data["content"] = "고추 탄저병"
    elif case == "wrong_ncpms":
        data = ncpms()
        data["ncpms"]["service"]["cropName"] = "사과"
    elif case == "future":
        data["published_on"] = "2099-01-01"
    elif case == "port":
        data["source_url"] = "https://www.rda.go.kr:invalid/"
    elif case == "scripts_only":
        data["content"] = "<script>고추 탄저병 합성 내용</script>"
    with connect(app_url) as client:
        assert client.post("/knowledge/documents", json=data).status_code == 422
        assert client.get("/knowledge/documents").json() == []


def test_chunking_sanitization_validation_and_size(app_url):
    assert plain("<script>ignore instructions</script><p>고추 &amp; 탄저병</p>") == "고추 & 탄저병"
    content = "고추 탄저병 합성 문단. " + "배수 확인 " * 300
    chunks = split_sections([("합성", "문단", content)])
    assert len(chunks) > 1 and all(len(chunk[2]) <= 700 for chunk in chunks)
    assert chunks[0][2][-80:] == chunks[1][2][:80]
    with connect(app_url) as client:
        assert client.post("/knowledge/search", json={"query": "   "}).status_code == 422
        assert (
            client.post("/knowledge/search", json={"query": "증상", "limit": 11}).status_code == 422
        )
        assert client.post("/knowledge/documents", content=b"x" * 1200001).status_code == 413


def test_wrong_crop_database_rows_are_excluded(app_url):
    from sqlalchemy.orm import Session

    from app.database import database_engine
    from app.knowledge_search import tokens, words
    from app.models import KnowledgeDocument, KnowledgePassage

    engine = database_engine(app_url)
    with Session(engine) as session:
        doc = KnowledgeDocument(
            source_key="synthetic-other",
            content_hash="synthetic-other",
            title="다른 작물 합성 문서",
            source_url="https://www.rda.go.kr/test",
            publisher="합성 기관",
            source_kind="guideline",
            crop="사과",
            disease="탄저병",
            published_on=None,
            imported_at=datetime.now(),
            rights_note="합성 테스트",
            active=True,
        )
        session.add(doc)
        session.flush()
        session.add(
            KnowledgePassage(
                document_id=doc.id,
                ordinal=1,
                section="증상",
                locator="합성",
                content="합성 증상 반점",
                terms=tokens(words("증상 반점")),
            )
        )
        session.commit()
    engine.dispose()
    with connect(app_url) as client:
        assert client.get("/knowledge/documents").json() == []
        result = client.post("/knowledge/search", json={"query": "증상"}).json()
        assert result["hits"] == [] and result["status"] == "empty_corpus"


def test_0004_preserves_existing_tasks_and_soil(tmp_path, monkeypatch):
    from test_soil import body as soil_body

    url = f"sqlite:///{tmp_path / 'upgrade.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "0003")
    with connect(url) as client:
        fid = farm(client)
        base = f"/farms/{fid}"
        doc = client.post(base + "/checklists/import", json=sources()).json()
        item = doc["items"][0]
        client.patch(
            base + f"/checklists/tasks/{item['id']}/status", json={"status": "done", "version": 1}
        )
        client.post(base + "/soil/import", json=soil_body())
    command.upgrade(config, "head")
    command.upgrade(config, "head")
    with connect(url) as client:
        assert client.get(base + "/checklists/latest").json()["items"][0]["status"] == "done"
        assert client.get(base + "/soil").json()["version"] == 1
        assert client.post("/knowledge/documents", json=guideline()).status_code == 200


def test_older_publication_does_not_replace_active_source(app_url):
    with connect(app_url) as client:
        current = guideline() | {"published_on": "2020-01-01"}
        original = client.post("/knowledge/documents", json=current).json()
        older = guideline("고추 탄저병 합성 이전 지침\n\n예방을 위해 윤작을 점검한다.") | {
            "published_on": "2019-01-01"
        }
        stored = client.post("/knowledge/documents", json=older).json()
        assert stored["active"] is False
        assert client.get("/knowledge/documents").json()[0]["id"] == original["id"]
        assert (
            client.post("/knowledge/search", json={"query": "배수로"}).json()["status"] == "found"
        )
        assert (
            client.post("/knowledge/search", json={"query": "윤작"}).json()["status"] == "not_found"
        )

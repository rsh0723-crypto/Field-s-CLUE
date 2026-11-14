"""Source-grounded excerpt search and explicit local document import."""

import hashlib
import json
from datetime import UTC, date, datetime
from typing import Literal
from urllib.parse import parse_qsl, urlsplit
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.checklists import KST, aware
from app.knowledge_search import out_of_scope, plain, rank, split_sections, tokens, words
from app.models import ChecklistBatch, KnowledgeDocument, KnowledgePassage
from app.routes import farm_exists

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
MAX_BODY = 1200000
FIELDS = {
    "symptoms": "증상",
    "developmentCondition": "발생생태",
    "infectionRoute": "전염경로",
    "preventionMethod": "방제방법",
    "biologyPrvnbeMth": "생물학적 방제",
    "chemicalPrvnbeMth": "화학적 방제",
}


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DocumentInput(Input):
    kind: Literal["guideline", "ncpms_detail"]
    title: str = Field(min_length=1, max_length=200)
    source_url: str = Field(min_length=1, max_length=2048)
    publisher: str = Field(min_length=1, max_length=120)
    crop: Literal["고추"] = "고추"
    disease: Literal["탄저병"] = "탄저병"
    published_on: date | None = None
    rights_note: str = Field(min_length=3, max_length=1000)
    confirmed_rights: Literal[True]
    confirmed_scope: Literal[True]
    content: str = Field(default="", max_length=200000)
    ncpms: dict | None = None

    @field_validator("source_url")
    @classmethod
    def safe_source(cls, value):
        parts = urlsplit(value)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.port not in {None, 443}
            or not parts.hostname.endswith(".go.kr")
            or any(c.isspace() for c in value)
            or "\\" in value
        ):
            raise ValueError("HTTPS 공공기관 원문 URL을 입력해 주세요.")
        if any(
            any(word in key.casefold() for word in ("key", "token", "password", "secret"))
            for key, _ in parse_qsl(parts.query) + parse_qsl(parts.fragment)
        ):
            raise ValueError("인증정보가 포함된 URL은 저장할 수 없습니다.")
        if (
            parts.hostname == "ncpms.rda.go.kr"
            and parts.path in {"", "/"}
            and not parts.query
            and not parts.fragment
        ):
            return "https://ncpms.rda.go.kr/"
        return value


class BootstrapInput(Input):
    farm_id: UUID
    confirmed_rights: Literal[True]


class SearchInput(Input):
    query: str = Field(min_length=1, max_length=200)
    crop: Literal["고추"] = "고추"
    disease: Literal["탄저병"] = "탄저병"
    limit: int = Field(default=5, ge=1, le=10)


class DocumentOutput(BaseModel):
    id: str
    title: str
    source_url: str
    publisher: str
    source_kind: str
    crop: str
    disease: str
    published_on: date | None
    imported_at: datetime
    rights_note: str
    active: bool
    revision: str
    passage_count: int


class Hit(BaseModel):
    passage_id: str
    ordinal: int
    section: str
    locator: str
    text: str
    document: DocumentOutput


class SearchOutput(BaseModel):
    status: Literal["found", "not_found", "empty_corpus", "needs_query", "out_of_scope"]
    message: str
    hits: list[Hit]
    searched_passages: int
    generated_answer: Literal[False] = False


def document_output(session, doc):
    count = session.scalar(
        select(func.count())
        .select_from(KnowledgePassage)
        .where(KnowledgePassage.document_id == doc.id)
    )
    return {
        "id": doc.id,
        "title": doc.title,
        "source_url": doc.source_url,
        "publisher": doc.publisher,
        "source_kind": doc.source_kind,
        "crop": doc.crop,
        "disease": doc.disease,
        "published_on": doc.published_on,
        "imported_at": aware(doc.imported_at),
        "rights_note": doc.rights_note,
        "active": doc.active,
        "revision": doc.content_hash[:12],
        "passage_count": count,
    }


def hit_output(session, passage, doc):
    return {
        "passage_id": passage.id,
        "ordinal": passage.ordinal,
        "section": passage.section,
        "locator": passage.locator,
        "text": passage.content,
        "document": document_output(session, doc),
    }


def prepare(body):
    if body.published_on and body.published_on > datetime.now(KST).date():
        raise ValueError("원자료 발행일을 확인해 주세요.")
    if body.kind == "ncpms_detail":
        if body.source_url not in {"https://ncpms.rda.go.kr/", "https://ncpms.rda.go.kr"}:
            raise ValueError("NCPMS 자료의 제공처 URL을 확인하세요.")
        service = (body.ncpms or {}).get("service")
        if (
            not isinstance(service, dict)
            or service.get("cropName") != "고추"
            or service.get("sickNameKor") != "탄저병"
        ):
            raise ValueError("고추 탄저병 NCPMS 상세 JSON을 선택해 주세요.")
        sections = []
        for field, label in FIELDS.items():
            value = service.get(field)
            if value is None or value == "":
                continue
            if not isinstance(value, str) or len(value) > 30000:
                raise ValueError("NCPMS 본문 필드의 형식을 확인하세요.")
            sections.append((label, f"SVC05 / D00000195 / {field}", value))
    else:
        if body.ncpms is not None:
            raise ValueError("지침 본문과 NCPMS JSON은 별도로 가져오세요.")
        content = plain(body.content)
        if len(content) < 20:
            raise ValueError("제목뿐 아니라 고추 탄저병 본문을 함께 입력해 주세요.")
        if "고추" not in content or "탄저병" not in content:
            raise ValueError("고추 탄저병 부분과 제목을 포함한 본문을 입력해 주세요.")
        sections = [("방제 지침", "가져온 원문", content)]
    return split_sections(sections)


def save_document(session, body, chunks):
    identity = [
        body.kind,
        body.source_url,
        body.crop,
        body.disease,
        "SVC05/D00000195" if body.kind == "ncpms_detail" else body.title,
    ]
    key = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
    digest = hashlib.sha256(
        json.dumps(
            [body.publisher, str(body.published_on), body.rights_note, chunks], ensure_ascii=False
        ).encode()
    ).hexdigest()
    existing = session.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.source_key == key, KnowledgeDocument.content_hash == digest
        )
    )
    if existing:
        return document_output(session, existing)
    current = session.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.source_key == key, KnowledgeDocument.active.is_(True)
        )
    )
    activate = not (
        current
        and current.published_on
        and body.published_on
        and body.published_on < current.published_on
    )
    try:
        if current and activate:
            changed = session.execute(
                update(KnowledgeDocument)
                .where(KnowledgeDocument.id == current.id, KnowledgeDocument.active.is_(True))
                .values(active=False)
            )
            if changed.rowcount != 1:
                raise HTTPException(409, "자료 판본이 변경됐습니다. 목록을 새로고침해 주세요.")
        doc = KnowledgeDocument(
            source_key=key,
            content_hash=digest,
            title=body.title,
            source_url=body.source_url,
            publisher=body.publisher,
            source_kind=body.kind,
            crop=body.crop,
            disease=body.disease,
            published_on=body.published_on,
            imported_at=datetime.now(UTC),
            rights_note=body.rights_note,
            active=activate,
        )
        session.add(doc)
        session.flush()
        for ordinal, (section, locator, content) in enumerate(chunks, 1):
            session.add(
                KnowledgePassage(
                    document_id=doc.id,
                    ordinal=ordinal,
                    section=section,
                    locator=locator,
                    content=content,
                    terms=tokens(words(section + " " + content)),
                )
            )
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            409, "동시에 자료가 변경됐습니다. 자료 목록을 새로고침해 주세요."
        ) from None
    return document_output(session, doc)


@router.get("/documents", response_model=list[DocumentOutput])
def documents(request: Request):
    with Session(request.app.state.engine) as session:
        docs = session.scalars(
            select(KnowledgeDocument)
            .where(
                KnowledgeDocument.crop == "고추",
                KnowledgeDocument.disease == "탄저병",
                KnowledgeDocument.active.is_(True),
            )
            .order_by(KnowledgeDocument.title)
        )
        return [document_output(session, doc) for doc in docs]


@router.post("/documents", response_model=DocumentOutput)
async def import_document(request: Request):
    content = bytearray()
    async for chunk in request.stream():
        content.extend(chunk)
        if len(content) > MAX_BODY:
            raise HTTPException(413, "전송 파일은 1.2MB 이하여야 합니다.")
    try:
        body = DocumentInput.model_validate_json(bytes(content))
        chunks = prepare(body)
    except ValidationError:
        raise HTTPException(422, "본문·출처·권한 확인 등 입력 항목을 확인해 주세요.") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    with Session(request.app.state.engine) as session:
        return save_document(session, body, chunks)


@router.post("/from-checklist", response_model=DocumentOutput)
def from_checklist(body: BootstrapInput, request: Request):
    with Session(request.app.state.engine) as session:
        farm_exists(session, body.farm_id)
        batch = session.scalar(
            select(ChecklistBatch)
            .where(ChecklistBatch.farm_id == str(body.farm_id))
            .order_by(ChecklistBatch.issued_at.desc(), ChecklistBatch.generated_at.desc())
        )
        if batch is None:
            raise HTTPException(
                409, "먼저 점검표 자료를 가져오거나 NCPMS 상세 JSON을 직접 선택해 주세요."
            )
        indexed = session.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.source_kind == "ncpms_detail",
                KnowledgeDocument.crop == "고추",
                KnowledgeDocument.disease == "탄저병",
                KnowledgeDocument.active.is_(True),
            )
        )
        if indexed:
            return document_output(session, indexed)
        service = {"cropName": "고추", "sickNameKor": "탄저병"}
        for item in batch.payload["items"]:
            evidence = item["evidence"]
            if evidence["source"] == "NCPMS" and evidence["field"] in FIELDS:
                service[evidence["field"]] = evidence["text"]
        body = DocumentInput(
            kind="ncpms_detail",
            title="고추 탄저병 · 점검함에 저장된 NCPMS 근거",
            source_url="https://ncpms.rda.go.kr/",
            publisher="농촌진흥청 NCPMS",
            rights_note="사용자가 기존 점검함 자료의 검색 재사용을 확인함",
            confirmed_rights=True,
            confirmed_scope=True,
            ncpms={"service": service},
        )
        try:
            chunks = prepare(body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        return save_document(session, body, chunks)


@router.post("/search", response_model=SearchOutput)
def search(body: SearchInput, request: Request):
    result = {"hits": [], "searched_passages": 0, "generated_answer": False}
    if out_of_scope(body.query):
        return result | {
            "status": "out_of_scope",
            "message": "현재는 고추 탄저병 자료만 검색합니다.",
        }
    if not words(body.query):
        return result | {
            "status": "needs_query",
            "message": "증상·비·예방 등 확인할 내용을 함께 입력해 주세요.",
        }
    with Session(request.app.state.engine) as session:
        rows = session.execute(
            select(KnowledgePassage, KnowledgeDocument)
            .join(KnowledgeDocument)
            .where(
                KnowledgeDocument.crop == body.crop,
                KnowledgeDocument.disease == body.disease,
                KnowledgeDocument.active.is_(True),
            )
            .limit(5001)
        ).all()
        if len(rows) > 5000:
            raise HTTPException(409, "검색 문단이 너무 많습니다. 자료 범위를 정리해 주세요.")
        result["searched_passages"] = len(rows)
        if not rows:
            return result | {
                "status": "empty_corpus",
                "message": "검색 자료가 없습니다. 아래에서 근거를 가져와 주세요.",
            }
        docs = {p.id: doc for p, doc in rows}
        ranked = rank(body.query, [p for p, _ in rows])[: body.limit]
        hits = [hit_output(session, passage, docs[passage.id]) for _, passage in ranked]
        return result | {
            "status": "found" if hits else "not_found",
            "message": "관련 원문 문단입니다. 검색 결과는 진단·위험 판정이 아닙니다."
            if hits
            else "등록된 자료에서 관련 근거가 확인되지 않았습니다.",
            "hits": hits,
        }


@router.get("/passages/{passage_id}", response_model=Hit)
def citation(passage_id: UUID, request: Request):
    with Session(request.app.state.engine) as session:
        passage = session.get(KnowledgePassage, str(passage_id))
        if passage is None:
            raise HTTPException(404, "근거 문단을 찾을 수 없습니다.")
        return hit_output(session, passage, session.get(KnowledgeDocument, passage.document_id))

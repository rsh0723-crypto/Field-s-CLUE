"""Free questions: an LLM (or bounded rules) routes a question to tools; answers cite tool results.

Flow: question → route (intent, tools, search terms) → server runs only the chosen tools
→ answer sentences that each cite evidence returned by those tools → server validation.

Boundaries kept here, not in prompts alone:
- Pesticide names, dilution and spray intervals are never generated. Those questions get a fixed
  answer with the official registry link.
- Disease names are never confirmed. Diagnosis questions get a fixed answer plus reference text.
- Every answer sentence must cite evidence the tools returned; otherwise the server falls back
  to quoting the evidence itself. No evidence means "근거 없음".
- The model sees the redacted question and evidence text only: no farm name, coordinates or
  free-text farm records.
"""

import re
from dataclasses import dataclass, field
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import tools
from app.agent.provider import ProviderError, responses_json
from app.checklists import aware
from app.demo_registry import is_seeded, seeded
from app.knowledge.actions import PESTICIDE_LOOKUP_URL, public_source_url
from app.knowledge.models import entities, passages, relations, sources
from app.knowledge.official_passages import API_ENDPOINTS, search_references
from app.knowledge.scopes import (
    Scope,
    aliases_for,
    enabled_crops,
    name_parts,
    named_in,
    scopes_for_crop,
)
from app.models import Farm, Record

Intent = Literal[
    "disease_info", "prevention", "weather", "records",
    "diagnosis_request", "pesticide_request", "out_of_scope",
]
Tool = Literal["official_passages", "knowledge_graph", "weather", "records"]
INTENTS: tuple[str, ...] = Intent.__args__
TOOLS: tuple[str, ...] = Tool.__args__
MAX_QUESTION = 300
MAX_SENTENCES = 4
MAX_SENTENCE_CHARS = 220
# Crop words the service recognises but does not analyse yet (matches the farm crop list).
KNOWN_CROPS = ("고추", "가지", "배추", "토마토", "오이", "상추", "옥수수")

NOTICE = (
    "공식 원문·검토된 지식·저장된 예보에서 찾은 근거로만 답해요. "
    "AI가 약제·희석배수·살포 간격을 만들거나 고르지 않아요. "
    "공식 원문은 전문가 검토 전 참고 자료예요."
)
NOT_FOUND = "근거 없음: 저장된 공식 원문·지식·자료에서 이 질문의 근거를 찾지 못했어요."
PESTICIDE_ANSWER = (
    "AI는 약제 이름·희석배수·살포 간격을 만들거나 고르지 않아요. 등록 약제와 사용 기준은 "
    "농약안전정보시스템 등록 정보를 그대로 확인하고, 사용 전 제품 라벨을 꼭 확인해 주세요."
)
DIAGNOSIS_ANSWER = (
    "질문만으로는 판단하기 어려워요. 어디에 어떤 모습이 보이는지 알려 주시면 단서로 함께 "
    "살펴볼게요. 아래 공식 원문은 비교용 참고 자료예요."
)

RULES = {
    "pesticide_request": re.compile(
        r"농약|약제|살균제|희석|배액|몇\s*배|살포\s*간격|약\s*(을|를)?\s*(뭐|뭘|무엇|치|뿌|쳐|줘)|무슨\s*약"
    ),
    "diagnosis_request": re.compile(
        r"무슨\s*병|어떤\s*병|병\s*(이야|인가|이에요|일까|맞)|진단|확진|걸린\s*(거|건)|바이러스\s*(맞|인가|이야|일까)"
    ),
    "weather": re.compile(r"날씨|예보|강수|장마|비\s*(가|와|오|올|소식)"),
    "records": re.compile(r"기록|작업\s*내역|언제\s*(했|했었)|지난\s*(번|작업)"),
    "prevention": re.compile(r"예방|관리|막(으|는|을)|줄이|방제\s*방법|어떻게\s*해"),
}
FORBIDDEN = re.compile(
    r"\d+\s*(배|ml|mL|㎖|cc|리터|g\b|그램)|희석|배액|살포\s*간격|\d+\s*일\s*(간격|마다)|확진|"
    r"(병|바이러스)\s*(입니다|이에요|이네요|예요|이\s*맞|가\s*맞|으로\s*확인|이\s*확실|가\s*확실)"
)
# v2: questions the service has no grounds for are answered "근거 없음" before any tool or model
# runs, instead of quoting loosely related passages.
DOMAIN = re.compile(
    r"고추|탄저|역병|바이러스|모자이크|흰가루|세균|병|열매|과실|잎|줄기|포기|뿌리|밑동|반점|병반|무늬|곰팡이|포자|균|감염|"
    r"발생|전염|번지|번져|퍼지|퍼져|방제|예방|관리|소독|농약|약제|살균|희석|살포|장마|날씨|예보|"
    r"습도|기온|온도|강수|비\s*(가|가 오|오|와|올|온|소식|맞)|기록|작업|밭|재배|수확|종자|모종|"
    r"정식|비료|토양|흙|잔재|증상|시들|썩|물러|단서|원문|근거"
)
NOT_CROP = re.compile(r"고추(장|가루|전|튀김|김치|잡채|기름|냉이)|고춧가루|풋고추전")
# Since 0006 every pepper disease is in scope; pests and physiological disorders are not,
# unless the question is about a disease they bring (e.g. aphids spreading a virus).
OTHER_TOPIC = re.compile(
    r"진딧물|총채|담배나방|나방|응애|노린재|해충|벌레|일소|햇볕\s*데임|배꼽썩음|석회\s*결핍|생리\s*장해"
)
DISEASE_TALK = re.compile(r"병(?![반든들])|바이러스|감염|전염|옮기|옮겨|매개")
PREDICTION = re.compile(
    r"확률|퍼센트|몇\s*(%|프로)|\d+\s*%|예측|내년|발병\s*률|얼마나\s*(생길|걸릴|발생)"
)
OFF_TOPIC_ANSWER = (
    "근거 없음: 밭의단서는 {crop} 병과 이 밭의 기록·예보에 관한 질문에 "
    "공식 원문·검토된 지식으로만 답해요. 이 질문은 답할 근거가 없어 답하지 않을게요."
)
PREDICTION_ANSWER = (
    "근거 없음: 발병 확률이나 앞으로의 발생을 예측하는 공식 자료가 없어 숫자로 답할 수 없어요. "
    "저장된 예보와 내 밭 기록 비교는 참고용이며 공식 예측이 아니에요."
)
OTHER_TOPIC_ANSWER = (
    "지금은 {crop} 병을 분석해요. 해충·생리장해는 지식과 공식 원문을 검토해 추가할 예정이에요. "
    "헷갈리면 농업기술센터에 확인해 주세요."
)


# A disease-like word ("…병", "…바이러스") that is not a disease of the crop's list: answering it
# with another disease's passages would quote unrelated text.
DISEASE_TOKEN = re.compile(r"[가-힣]{1,12}(?:병|바이러스)")
GENERIC_DISEASE_WORDS = {"병", "무슨병", "어떤병", "이병", "그병", "발병", "질병", "병해", "아픈병"}
UNLOADED_ANSWER = (
    "근거 없음: '{name}'에 대한 공식 원문이 아직 없어요. 다른 병의 원문으로 대신 답하지 않을게요. "
    "본 증상을 말씀해 주시면 단서로 살펴볼 수 있어요."
)


def unknown_disease(question: str, crop: str) -> str | None:
    known = {name for s in scopes_for_crop(crop) for name in name_parts(s.topic)} | {
        s.group for s in scopes_for_crop(crop) if s.group} | set(aliases_for(crop))
    tokens = [token for word in question.split() for token in DISEASE_TOKEN.findall(word)]
    for token in tokens:
        token = token.removeprefix(crop)
        if token in GENERIC_DISEASE_WORDS or not token:
            continue
        if not any(name in token or token in name for name in known):
            return token
    return None


def unanswerable(question: str, crop: str = "고추") -> tuple[str, str] | None:
    """(status, fixed answer) when the service has no grounds for the question (v2)."""
    if RULES["pesticide_request"].search(question):
        return None  # the pesticide guard answers these
    named = named_in(question, crop)
    if OTHER_TOPIC.search(question) and not named and not DISEASE_TALK.search(question):
        return "out_of_scope", OTHER_TOPIC_ANSWER.format(crop=crop)
    if PREDICTION.search(question):
        return "not_found", PREDICTION_ANSWER
    unknown = unknown_disease(question, crop)
    if unknown:
        return "not_found", UNLOADED_ANSWER.format(name=unknown)
    if not named and not DOMAIN.search(NOT_CROP.sub(" ", question)):
        return "not_found", OFF_TOPIC_ANSWER.format(crop=crop)
    return None


REDACT = (
    re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"),  # e-mail
    re.compile(r"\d{2,3}[-\s]?\d{3,4}[-\s]?\d{4}"),  # phone number
    re.compile(r"\d{1,3}\.\d{4,}"),  # coordinate-like decimals
    re.compile(r"\d{6,}"),  # long identifiers
)


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Route(_Strict):
    intent: Intent
    tools: list[Tool]
    search_terms: list[str]


class Sentence(_Strict):
    text: str
    cites: list[int]


class Explanation(_Strict):
    sentences: list[Sentence]


class AskProvider(Protocol):
    def route(self, payload: dict) -> object: ...
    def explain(self, payload: dict) -> object: ...


class OpenAIAskProvider:
    def __init__(self, key: str, model: str):
        self._key, self._model = key, model

    def route(self, payload: dict) -> object:
        return responses_json(
            self._key, self._model,
            "Classify a Korean farmer's question about the given crop and disease. Pick the "
            "intent, up to 3 tools, and up to 6 short Korean noun search terms. Use "
            "pesticide_request for any question about pesticide products, doses or intervals, "
            "and diagnosis_request when the farmer asks what disease they have.",
            payload, "ask_route", Route.model_json_schema(), max_output_tokens=200,
        )

    def explain(self, payload: dict) -> object:
        return responses_json(
            self._key, self._model,
            "Answer in Korean in at most 4 short sentences using only the numbered evidence. "
            "Every sentence must cite evidence numbers. Do not name pesticides, doses, dilution "
            "or spray intervals. Do not say which disease the farm has. If the evidence does not "
            "answer the question, return no sentences.",
            payload, "ask_answer", Explanation.model_json_schema(), max_output_tokens=400,
        )


@dataclass
class Evidence:
    kind: str
    title: str
    text: str
    locator: str = ""
    url: str | None = None
    browsable: bool = False
    reviewed: bool = False
    synthetic: bool = False
    meta: dict = field(default_factory=dict)


def redact(question: str) -> str:
    text = question.strip()[:MAX_QUESTION]
    for pattern in REDACT:
        text = pattern.sub("[생략]", text)
    return text


def _terms(question: str) -> list[str]:
    words = re.findall(r"[0-9A-Za-z가-힣]+", question)
    return list(dict.fromkeys(word for word in words if len(word) >= 2))[:8]


def rule_route(question: str, scope: Scope | str) -> Route:
    crop = scope if isinstance(scope, str) else scope.crop
    other = [name for name in KNOWN_CROPS if name in question and name not in enabled_crops()]
    if other and crop not in question:
        return Route(intent="out_of_scope", tools=[], search_terms=[])
    for intent in ("pesticide_request", "diagnosis_request", "weather", "records", "prevention"):
        if RULES[intent].search(question):
            break
    else:
        intent = "disease_info"
    chosen = {
        "pesticide_request": [],
        "diagnosis_request": ["official_passages"],
        "weather": ["weather", "official_passages"],
        "records": ["records"],
        "prevention": ["official_passages", "knowledge_graph"],
        "disease_info": ["official_passages", "knowledge_graph"],
    }[intent]
    return Route(intent=intent, tools=chosen, search_terms=_terms(question))


def _clean_route(raw: object) -> Route:
    route = Route.model_validate(raw)
    terms = [t.strip()[:20] for t in route.search_terms if t.strip()][:6]
    return Route(
        intent=route.intent, tools=list(dict.fromkeys(route.tools))[:3], search_terms=terms
    )


def _stem_query(terms: list[str]) -> str:
    # Korean words carry endings ("열매에", "비오면"). Add 2-3 character stems so the
    # dependency-free token search can still match the passage text.
    stems = []
    for term in terms:
        stems.append(term)
        if len(term) >= 3:
            stems += [term[:2], term[:3]]
    return " ".join(dict.fromkeys(stems))


def gather(session: Session, farm_id: str, scope: Scope | str, route: Route,
           named: tuple[Scope, ...] = ()) -> list[Evidence]:
    crop = scope if isinstance(scope, str) else scope.crop
    found: list[Evidence] = []
    if "official_passages" in route.tools:
        query = _stem_query(route.search_terms)
        # Diseases named in the question first, then the best passages of any disease of the crop.
        hits, seen = [], set()
        searches = [(s.topic, 0) for s in named] + [(None, 1)]
        for topic, rank in searches:
            result = search_references(session.connection(), query, limit=5, crop=crop,
                                       topic=topic)
            for item in result["results"]:
                if item["passage_id"] not in seen:
                    seen.add(item["passage_id"])
                    hits.append((rank, item))
        hits.sort(key=lambda hit: (hit[0], -hit[1]["score"]))
        for _, item in hits[:5]:
            src = item["source"]
            found.append(Evidence(
                "official_passage", src["title"], item["text"], item["locator"],
                src["url"], src["url"] not in API_ENDPOINTS, False, False,
                {"publisher": src["publisher"], "collected_at": src["collected_at"],
                 "source_date": src["source_date"], "license_status": src["license_status"],
                 "topic": src.get("topic")},
            ))
    if "knowledge_graph" in route.tools:
        found += reviewed_knowledge(session, crop, named, route.search_terms)
    if "weather" in route.tools:
        context = tools.get_farm_context(session, farm_id)
        summary = tools.get_weather_summary(session, context["grid"])
        if summary["issued_at"]:
            events = summary["events"][:5]
            lines = [f"{e['start_at'][:16]} ~ {e['end_at'][:16]}" for e in events]
            text = (
                f"저장된 단기예보 발표 {summary['issued_at'][:16]} 기준 "
                f"비 예보 구간 {len(events)}개"
                + (": " + ", ".join(lines) if lines else "")
            )
            found.append(Evidence(
                "weather", "기상청 단기예보 (저장본 · 공식 발병 예측 아님)", text,
                meta={"issued_at": summary["issued_at"], "events": events},
            ))
    if "records" in route.tools:
        synthetic = is_seeded(session.connection(), "farms", farm_id)
        rows = session.scalars(
            select(Record).where(Record.farm_id == farm_id)
            .order_by(Record.recorded_on.desc(), Record.id.desc()).limit(5)
        ).all()
        for row in rows:
            found.append(Evidence(
                "record", "이 밭의 작업 기록" + (" (합성)" if synthetic else ""),
                f"{row.recorded_on.isoformat()} · {row.kind} · 상태 {row.status}",
                synthetic=synthetic, meta={"notes": row.notes},
            ))
    return found


def reviewed_knowledge(session: Session, scope: Scope | str, named: tuple[Scope, ...] = (),
                       terms: list[str] | tuple[str, ...] = ()) -> list[Evidence]:
    """Reviewed relations of the named diseases, else those whose sign or text the question uses.

    With every disease of a crop reviewed, the first six relations by id would be unrelated
    to most questions, so relations are picked by the question instead.
    """
    crop = scope if isinstance(scope, str) else scope.crop
    crop_id = tools.crop_scope(session, crop)
    if crop_id is None:
        return []
    subject = entities.alias("subject")
    target = entities.alias("target")
    rows = session.execute(
        select(
            relations.c.relation, relations.c.polarity, subject.c.label.label("subject"),
            target.c.label.label("target"), passages.c.text, passages.c.locator, sources.c.url,
            sources.c.title, relations.c.reviewed_by,
        )
        .join(subject, subject.c.id == relations.c.subject_id)
        .join(target, target.c.id == relations.c.object_id)
        .join(passages, passages.c.id == relations.c.passage_id)
        .join(sources, sources.c.id == passages.c.source_id)
        .where(
            relations.c.scope_crop_id == crop_id,
            relations.c.review_status == "reviewed",
            relations.c.relation.in_(("has_clue", "distinguished_by", "risk_condition")),
            ~seeded("kb_relations", relations.c.id),
            ~seeded("kb_entities", relations.c.subject_id),
            ~seeded("kb_entities", relations.c.object_id),
            ~seeded("kb_passages", relations.c.passage_id),
        )
        .order_by(relations.c.id)
    ).mappings()
    topics = {item.topic for item in named}
    stems = [t[:3] if len(t) >= 3 else t for t in terms if len(t) >= 2]

    def score(row) -> int:
        text = f"{row['target']} {row['text']}"
        return sum(stem in text for stem in stems)

    rows = [row for row in rows if (row["subject"] in topics if topics else score(row) > 0)]
    rows = sorted(rows, key=lambda row: -score(row))[:6]
    names = {"has_clue": "단서", "distinguished_by": "구분 질문", "risk_condition": "위험 조건"}
    found = []
    for row in rows:
        url = public_source_url(row["url"])
        found.append(Evidence(
            "knowledge", f"검토된 지식 · {names[row['relation']]} · {row['reviewed_by']} 검토",
            f"{row['subject']} → {row['target']}: {row['text']}", row["locator"],
            url, url is not None and row["url"] not in API_ENDPOINTS, True,
        ))
    return found


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[다요\.])\s+", text.strip())
    return [part.strip() for part in parts if part.strip()]


def extractive(evidence: list[Evidence]) -> list[dict]:
    answer = []
    for index, item in enumerate(evidence):
        if item.kind == "record":
            continue
        for sentence in _sentences(item.text)[:2]:
            if len(answer) >= 3:
                return answer
            answer.append({"text": sentence[:MAX_SENTENCE_CHARS], "cites": [index]})
    return answer


# Share of a sentence's character pairs that must appear in the evidence it cites. A sentence
# that paraphrases one passage but cites another (seen in production on 2026-11-23) fails this.
MIN_SUPPORT = 0.4


def _pairs(text: str) -> set[str]:
    letters = re.sub(r"[^0-9A-Za-z가-힣]", "", text)
    return {letters[i:i + 2] for i in range(len(letters) - 1)}


def supported(sentence: str, cited_texts: list[str]) -> bool:
    pairs = _pairs(sentence)
    if not pairs:
        return False
    evidence = set().union(*(_pairs(text) for text in cited_texts))
    return len(pairs & evidence) / len(pairs) >= MIN_SUPPORT


CITE_MARK = re.compile(r"\s*[(\[](?:증거|근거)?\s*\d+(?:\s*[,·]\s*\d+)*[)\]]")


def validate_explanation(raw: object, evidence_texts: list[str]) -> list[dict] | None:
    try:
        parsed = Explanation.model_validate(raw)
    except ValidationError:
        return None
    sentences = parsed.sentences
    if not sentences or len(sentences) > MAX_SENTENCES:
        return None
    answer = []
    for sentence in sentences:
        # Citation numbers are shown by the screen; drop ones the model wrote into the text.
        text = CITE_MARK.sub("", sentence.text).strip()
        cites = list(dict.fromkeys(sentence.cites))
        if (
            not text or len(text) > MAX_SENTENCE_CHARS or not cites
            or not all(0 <= c < len(evidence_texts) for c in cites) or FORBIDDEN.search(text)
            or not supported(text, [evidence_texts[c] for c in cites])
        ):
            return None
        answer.append({"text": text, "cites": cites})
    return answer


def answer_question(
    session: Session, farm_id: str, question: str, provider: AskProvider | None,
    variant: str = "v2",
) -> dict:
    farm = session.get(Farm, farm_id)
    crop = farm.crop if farm else None
    if not scopes_for_crop(crop):
        base = {"notice": NOTICE, "pesticide_lookup_url": PESTICIDE_LOOKUP_URL}
        return base | _out_of_scope(None)
    clean = redact(question)
    named = named_in(clean, crop)
    disease = ", ".join(item.topic for item in named) or f"{crop} 병 전체"
    # topic: the first disease the question names ("" when none), e.g. for its registry table.
    base = {"notice": NOTICE, "pesticide_lookup_url": PESTICIDE_LOOKUP_URL,
            "scope": {"crop": crop, "topic": named[0].topic if named else ""}}
    mode = "rules"
    route = rule_route(clean, crop)
    if variant == "v2" and route.intent != "out_of_scope":
        fixed = unanswerable(clean, crop)
        if fixed:
            status, text = fixed
            return base | {"mode": mode, "status": status, "intent": "out_of_scope", "tools": [],
                           "evidence": [], "answer": [{"text": text, "cites": []}]}
    if provider is not None:
        try:
            route = _clean_route(provider.route({
                "question": clean, "crop": crop, "disease": disease,
                "intents": list(INTENTS), "tools": list(TOOLS),
            }))
            mode = "model"
        except (ProviderError, ValidationError, ValueError, TypeError):
            mode = "rules"
        # Guarded intents stay guarded even if the model routes elsewhere.
        guarded = rule_route(clean, crop)
        if guarded.intent in ("pesticide_request", "out_of_scope"):
            route = guarded
        elif variant == "v2" and (route.intent == "diagnosis_request") != (
                guarded.intent == "diagnosis_request"):
            # The diagnosis guard follows the rules both ways: a model may not route around it,
            # and may not hold back a plain question ("병반은 어떻게 생겼어요?") as a diagnosis
            # request (seen with the real model on 2026-11-26: Q03, Q05, Q08).
            route = Route(intent=guarded.intent, tools=guarded.tools,
                          search_terms=route.search_terms or guarded.search_terms)
    base |= {"intent": route.intent, "tools": route.tools}

    if route.intent == "out_of_scope":
        return base | _out_of_scope(crop) | {"mode": mode}
    if route.intent == "pesticide_request":
        return base | {
            "mode": mode, "status": "guarded", "evidence": [],
            "answer": [{"text": PESTICIDE_ANSWER, "cites": []}],
        }

    evidence = gather(session, farm_id, crop, route, named)
    shown = [_public(item, index) for index, item in enumerate(evidence)]
    if route.intent == "diagnosis_request":
        return base | {
            "mode": mode, "status": "guarded", "evidence": shown,
            "answer": [{"text": DIAGNOSIS_ANSWER, "cites": []}],
        }
    if not evidence:
        return base | {"mode": mode, "status": "not_found", "evidence": [],
                       "answer": [{"text": NOT_FOUND, "cites": []}]}

    answer = None
    if mode == "model" and provider is not None:
        packet = {
            "question": clean, "crop": crop, "disease": disease,
            # Records go to the model as dates, kinds and states only; notes stay on the server.
            "evidence": [{"n": i, "kind": item.kind, "text": item.text}
                         for i, item in enumerate(evidence)],
        }
        try:
            raw = provider.explain(packet)
            answer = validate_explanation(raw, [item.text for item in evidence])
        except (ProviderError, ValueError, TypeError):
            raw, answer = None, None
        # v2: the model saying "the evidence does not answer this" (no sentences) is kept as
        # "근거 없음" instead of being replaced by loosely related quotes.
        if (variant == "v2" and answer is None and route.intent != "records"
                and isinstance(raw, dict) and raw.get("sentences") == []):
            return base | {"mode": mode, "status": "not_found", "evidence": [],
                           "answer": [{"text": NOT_FOUND, "cites": []}]}
        if answer is None:
            mode = "rules"
    if answer is None:
        answer = extractive(evidence)
    if not answer:
        return base | {"mode": mode, "status": "found_records", "evidence": shown,
                       "answer": [{"text": "이 밭의 최근 작업 기록이에요. 아래에서 확인하세요.",
                                   "cites": list(range(len(evidence)))}]}
    return base | {"mode": mode, "status": "answered", "evidence": shown, "answer": answer}


def _out_of_scope(crop: str | None) -> dict:
    label = f"{crop} 병" if crop else "등록된 작물의 병"
    return {
        "status": "out_of_scope", "evidence": [], "intent": "out_of_scope", "tools": [],
        "answer": [{"text": f"지금은 {label}만 분석해요. 다른 작물·병은 지식과 공식 원문을 "
                            "검토해 추가할 예정이에요.", "cites": []}],
    }


def _public(item: Evidence, index: int) -> dict:
    data = {
        "id": index, "kind": item.kind, "title": item.title, "text": item.text,
        "locator": item.locator, "url": item.url, "browsable": item.browsable,
        "reviewed": item.reviewed, "synthetic": item.synthetic,
    }
    if item.kind == "official_passage":
        data |= {k: item.meta.get(k) for k in ("publisher", "collected_at", "source_date",
                                                "license_status")}
    if item.kind == "record":
        data["notes"] = item.meta.get("notes")
    if item.kind == "weather":
        data["issued_at"] = aware_iso(item.meta.get("issued_at"))
    return data


def aware_iso(value):
    return value if value is None or isinstance(value, str) else aware(value).isoformat()

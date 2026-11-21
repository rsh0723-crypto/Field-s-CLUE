"""Display reviewed general actions and a static official pesticide lookup."""

from dataclasses import dataclass

from pydantic import HttpUrl, ValidationError
from sqlalchemy import and_, select
from sqlalchemy.engine import Connection

from app.demo_registry import seeded
from app.knowledge.models import action_display_policies, entities, passages, relations, sources

PESTICIDE_LOOKUP_URL = "https://psis.rda.go.kr/psis/agc/res/agchmRegistStusLst.ps"


@dataclass(frozen=True)
class ReviewedAction:
    action_id: str
    scope_crop_id: str
    label: str
    description: str
    source_url: str


@dataclass(frozen=True)
class ReviewedActions:
    actions: tuple[ReviewedAction, ...]
    pesticide_lookup_url: str = PESTICIDE_LOOKUP_URL


def public_source_url(value: str) -> str | None:
    try:
        url = HttpUrl(value)
    except ValidationError:
        return None
    if url.username is not None or url.password is not None:
        return None
    return str(url)


def get_reviewed_actions(connection: Connection, candidate_id: str) -> ReviewedActions:
    candidate = entities.alias("action_candidate")
    crop = entities.alias("action_scope")
    statement = (
        select(
            entities.c.id.label("action_id"),
            relations.c.scope_crop_id,
            entities.c.label,
            entities.c.description,
            sources.c.url,
        )
        .select_from(relations)
        .join(candidate, candidate.c.id == relations.c.subject_id)
        .join(crop, crop.c.id == relations.c.scope_crop_id)
        .join(entities, entities.c.id == relations.c.object_id)
        .join(
            action_display_policies,
            and_(
                action_display_policies.c.action_id == entities.c.id,
                action_display_policies.c.entity_version == entities.c.version,
            ),
        )
        .join(passages, passages.c.id == relations.c.passage_id)
        .join(sources, sources.c.id == passages.c.source_id)
        .where(
            candidate.c.id == candidate_id,
            candidate.c.kind == "candidate",
            crop.c.kind == "crop",
            entities.c.kind == "action",
            action_display_policies.c.kind == "general",
            relations.c.relation == "treated_by",
            relations.c.review_status == "reviewed",
            ~seeded("kb_relations", relations.c.id),
            ~seeded("kb_entities", entities.c.id),
            ~seeded("kb_entities", candidate.c.id),
            ~seeded("kb_entities", crop.c.id),
            ~seeded("kb_passages", passages.c.id),
            ~seeded("kb_sources", sources.c.id),
        )
        .distinct()
        .order_by(relations.c.scope_crop_id, entities.c.id, sources.c.url)
    )
    actions = []
    for row in connection.execute(statement):
        source_url = public_source_url(row.url)
        if source_url is not None:
            actions.append(
                ReviewedAction(
                    row.action_id, row.scope_crop_id, row.label, row.description, source_url
                )
            )
    return ReviewedActions(tuple(actions))

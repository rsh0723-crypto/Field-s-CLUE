from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cases.models import case_observations, case_photos
from app.checklists import aware
from app.demo_registry import is_seeded, seeded
from app.farm_location import saved_grid
from app.knowledge.actions import public_source_url
from app.knowledge.models import entities, passages, relations, sources
from app.models import Farm
from app.refresh import latest_batch
from app.rules.candidates import Observation, PhotoQuality, Relation
from app.rules.candidates import rank_candidates as apply_rules
from app.weather.models import forecast_releases, rain_events


def get_farm_context(session: Session, farm_id: str) -> dict:
    crop = session.scalar(select(Farm.crop).where(Farm.id == farm_id))
    saved = saved_grid(session, farm_id)
    grid = (saved.grid_nx, saved.grid_ny) if saved is not None else None
    if grid is None and (batch := latest_batch(session, farm_id)) is not None:
        summary = batch.payload["forecast"]
        grid = (summary["nx"], summary["ny"])
    return {"crop": crop, "growth_stage": None, "district": None, "grid": grid}


def get_weather_summary(session: Session, grid: tuple[int, int] | None) -> dict:
    result = {"official_prediction": False, "issued_at": None, "events": []}
    if grid is None:
        return result
    nx, ny = grid
    issued = session.scalar(
        select(forecast_releases.c.issued_at)
        .where(forecast_releases.c.grid_nx == nx, forecast_releases.c.grid_ny == ny)
        .order_by(forecast_releases.c.issued_at.desc())
        .limit(1)
    )
    result["issued_at"] = aware(issued).isoformat() if issued else None
    rows = session.execute(
        select(rain_events.c.start_at, rain_events.c.end_at)
        .where(
            rain_events.c.grid_nx == nx,
            rain_events.c.grid_ny == ny,
            rain_events.c.status == "forecast",
            rain_events.c.end_at >= datetime.now(UTC),
        )
        .order_by(rain_events.c.start_at)
        .limit(20)
    )
    result["events"] = [
        {"start_at": aware(row.start_at).isoformat(), "end_at": aware(row.end_at).isoformat()}
        for row in rows
    ]
    return result


def crop_scope(session: Session, label: str) -> str | None:
    matched = session.scalars(
        select(entities.c.id).where(
            entities.c.kind == "crop", entities.c.label == label,
            ~seeded("kb_entities", entities.c.id),
        ).limit(2)
    ).all()
    return matched[0] if len(matched) == 1 else None


def reviewed_clue_ids(session: Session, crop_id: str | None) -> set[str]:
    if crop_id is None:
        return set()
    return set(
        session.scalars(
            select(relations.c.object_id)
            .join(entities, entities.c.id == relations.c.object_id)
            .where(
                relations.c.scope_crop_id == crop_id,
                relations.c.relation == "has_clue",
                relations.c.review_status == "reviewed",
                entities.c.kind == "clue",
                ~seeded("kb_relations", relations.c.id),
                ~seeded("kb_entities", entities.c.id),
                ~seeded("kb_entities", relations.c.subject_id),
                ~seeded("kb_entities", relations.c.scope_crop_id),
                ~seeded("kb_passages", relations.c.passage_id),
            )
        )
    )


def reviewed_relations(session: Session, crop_id: str) -> list[Relation]:
    """Reviewed, non-synthetic relations of one crop, as the rule engine reads them."""
    applicable = session.execute(
        select(relations).where(
            relations.c.scope_crop_id == crop_id,
            relations.c.review_status == "reviewed",
            ~seeded("kb_relations", relations.c.id),
            ~seeded("kb_entities", relations.c.subject_id),
            ~seeded("kb_entities", relations.c.object_id),
            ~seeded("kb_entities", relations.c.scope_crop_id),
            ~seeded("kb_passages", relations.c.passage_id),
        )
    ).all()
    knowledge = [
        Relation(
            row.subject_id,
            row.relation,
            row.object_id,
            row.scope_crop_id,
            row.review_status,
            row.polarity,
            row.strength,
        )
        for row in applicable
    ]
    return knowledge


def rank_candidates(session: Session, case_id: str, crop_id: str | None):
    if crop_id is None or is_seeded(session, "cases", case_id):
        return apply_rules("", (), ())
    knowledge = reviewed_relations(session, crop_id)
    observed = session.execute(
        select(case_observations.c.clue_id, case_observations.c.state).where(
            case_observations.c.case_id == case_id, case_observations.c.source == "farmer",
            ~seeded("case_observations", case_observations.c.id),
            ~seeded("kb_entities", case_observations.c.clue_id),
        )
    )
    photos = session.execute(
        select(case_photos.c.part_entity_id, case_photos.c.quality).where(
            case_photos.c.case_id == case_id,
            ~seeded("case_photos", case_photos.c.id),
            ~seeded("kb_entities", case_photos.c.part_entity_id),
        )
    )
    return apply_rules(
        crop_id,
        knowledge,
        (Observation(*row) for row in observed),
        photos=(PhotoQuality(*row) for row in photos),
    )


def next_question(ranking):
    return asdict(ranking.question) if ranking.question is not None else None


def search_sources(session: Session, query: str, crop: str, candidate: str) -> list[dict]:
    """Search the reviewed clue passages scoped to one candidate and crop; local only."""
    statement = (
        select(passages.c.id, passages.c.text, passages.c.locator, sources.c.url)
        .join(relations, relations.c.passage_id == passages.c.id)
        .join(sources, sources.c.id == passages.c.source_id)
        .where(
            relations.c.scope_crop_id == crop,
            relations.c.subject_id == candidate,
            relations.c.relation == "has_clue",
            relations.c.review_status == "reviewed",
            ~seeded("kb_relations", relations.c.id),
            ~seeded("kb_passages", passages.c.id),
            ~seeded("kb_sources", sources.c.id),
            ~seeded("kb_entities", relations.c.subject_id),
            ~seeded("kb_entities", relations.c.object_id),
            ~seeded("kb_entities", relations.c.scope_crop_id),
        )
        .distinct()
        .order_by(passages.c.id)
        .limit(5)
    )
    if query.strip():
        statement = statement.where(passages.c.text.contains(query.strip(), autoescape=True))
    return [
        dict(row) | {"url": url}
        for row in session.execute(statement).mappings()
        if (url := public_source_url(row["url"])) is not None
    ]

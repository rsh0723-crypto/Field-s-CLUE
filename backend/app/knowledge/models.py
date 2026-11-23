from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)

from app.models import Base

metadata = Base.metadata
sources = Table(
    "kb_sources",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("title", String(240), nullable=False),
    Column("url", Text, nullable=False),
    Column("publisher", String(160), nullable=False),
    Column("published_at", DateTime(timezone=True)),
    Column("collected_at", DateTime(timezone=True), nullable=False),
    Column("license", String(160), nullable=False),
)
passages = Table(
    "kb_passages",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("source_id", ForeignKey("kb_sources.id"), nullable=False),
    Column("ordinal", Integer, nullable=False),
    Column("text", Text, nullable=False),
    Column("locator", String(240), nullable=False),
    UniqueConstraint("source_id", "ordinal"),
    CheckConstraint("ordinal > 0", name="ck_kb_passages_ordinal"),
)
entities = Table(
    "kb_entities",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("kind", String(20), nullable=False),
    Column("label", String(160), nullable=False),
    Column("description", Text, nullable=False),
    Column("version", Integer, nullable=False),
    CheckConstraint(
        "kind IN ('crop', 'part', 'clue', 'candidate', 'question', 'action')",
        name="ck_kb_entities_kind",
    ),
    CheckConstraint("version > 0", name="ck_kb_entities_version"),
)
relations = Table(
    "kb_relations",
    metadata,
    Column("id", String(80), primary_key=True),
    Column("subject_id", ForeignKey("kb_entities.id"), nullable=False),
    Column("relation", String(24), nullable=False),
    Column("object_id", ForeignKey("kb_entities.id"), nullable=False),
    Column("polarity", String(12)),
    Column("strength", Integer),
    Column("scope_crop_id", ForeignKey("kb_entities.id"), nullable=False),
    Column("passage_id", ForeignKey("kb_passages.id")),
    Column("review_status", String(12), nullable=False, server_default="draft"),
    Column("reviewed_by", String(160)),
    Column("reviewed_at", DateTime(timezone=True)),
    Column("version", Integer, nullable=False),
    CheckConstraint(
        "relation IN ('applies_to', 'has_clue', 'distinguished_by', "
        "'treated_by', 'risk_condition')",
        name="ck_kb_relations_relation",
    ),
    CheckConstraint(
        "polarity IN ('support', 'counter', 'exclude')", name="ck_kb_relations_polarity"
    ),
    CheckConstraint("relation <> 'has_clue' OR polarity IS NOT NULL", name="ck_kb_clue_polarity"),
    CheckConstraint("strength > 0", name="ck_kb_relations_strength"),
    CheckConstraint(
        "relation <> 'risk_condition' OR passage_id IS NOT NULL", name="ck_kb_risk_source"
    ),
    CheckConstraint(
        "review_status IN ('draft', 'reviewed', 'retired')", name="ck_kb_review_status"
    ),
    CheckConstraint(
        "review_status <> 'reviewed' OR "
        "(reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL AND passage_id IS NOT NULL)",
        name="ck_kb_review_provenance",
    ),
    CheckConstraint("version > 0", name="ck_kb_relations_version"),
)
code_mappings = Table(
    "kb_code_mappings",
    metadata,
    Column("entity_id", ForeignKey("kb_entities.id"), primary_key=True),
    Column("system", String(20), primary_key=True),
    Column("code", String(80), primary_key=True),
    Column("note", Text, nullable=False),
    CheckConstraint("system IN ('ncpms', 'pesticide', 'plant119')", name="ck_kb_mapping_system"),
)

action_display_policies = Table(
    "kb_action_display_policies",
    metadata,
    Column("action_id", ForeignKey("kb_entities.id"), primary_key=True),
    Column("entity_version", Integer, primary_key=True),
    Column("kind", String(12), nullable=False),
    CheckConstraint("entity_version > 0", name="ck_kb_action_display_version"),
    CheckConstraint("kind IN ('general', 'pesticide')", name="ck_kb_action_display_kind"),
)


# Official text kept for reading only. Loading a source here is not an expert review:
# relations stay draft until a person reviews them through the existing review path.
reference_sources = Table(
    "kb_reference_sources",
    metadata,
    Column("source_id", ForeignKey("kb_sources.id"), primary_key=True),
    Column("crop", String(20), nullable=False),
    Column("topic", String(40), nullable=False),
    Column("acquisition", String(20), nullable=False),
    Column("acquisition_note", Text, nullable=False),
    # Original retrieval time; NULL means unknown, never the load time.
    Column("collected_at", DateTime(timezone=True)),
    # Date label exactly as the source shows it; NULL means unknown.
    Column("source_date", String(80)),
    Column("license_status", String(12), nullable=False),
    Column("content_sha256", String(64), nullable=False, unique=True),
    Column("loaded_at", DateTime(timezone=True), nullable=False),
    # Retired sources stay stored (history, citations) but no longer appear in search.
    Column("retired_at", DateTime(timezone=True)),
    Column("retired_reason", Text),
    CheckConstraint(
        "acquisition IN ('saved_copy', 'web_capture', 'file_download', 'api_response')",
        name="ck_kb_reference_acquisition",
    ),
    CheckConstraint(
        "license_status IN ('confirmed', 'unconfirmed')", name="ck_kb_reference_license"
    ),
)

TABLES = (
    sources,
    passages,
    entities,
    relations,
    code_mappings,
    action_display_policies,
    reference_sources,
)

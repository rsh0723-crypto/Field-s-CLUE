"""Create the differential knowledge tables without modifying existing tables."""

from alembic import op
from sqlalchemy import (
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

revision = "0004_kb"
down_revision = "0003"
branch_labels = None
depends_on = None

metadata = MetaData()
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

TABLES = (sources, passages, entities, relations, code_mappings)


def upgrade():
    bind = op.get_bind()
    metadata.create_all(bind, tables=TABLES, checkfirst=False)
    if bind.dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

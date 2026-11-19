"""Add case records and action history without changing existing tables."""

from alembic import op
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)

revision = "0005_cases"
down_revision = "0004_kb"
branch_labels = None
depends_on = None

metadata = MetaData()
Table("farms", metadata, Column("id", String(36), primary_key=True))
cases = Table(
    "cases",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("farm_id", ForeignKey("farms.id"), index=True, nullable=False),
    Column("season", String(32), nullable=False),
    Column("opened_at", DateTime(timezone=True), nullable=False),
    Column("status", String(32), nullable=False),
    Column("rule_version", String(80)),
    Column("kb_version", String(80)),
)
case_photos = Table(
    "case_photos",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("case_id", ForeignKey("cases.id"), nullable=False),
    Column("part_entity_id", String(80), nullable=False),
    Column("stored_path", Text, nullable=False),
    Column("sha256", String(64), nullable=False),
    Column("quality", String(12), nullable=False),
    Column("exif_stripped", Boolean, nullable=False),
    UniqueConstraint("case_id", "id"),
    CheckConstraint("quality IN ('ok', 'retake', 'unreadable')", name="ck_case_photo_quality"),
)
case_observations = Table(
    "case_observations",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("case_id", ForeignKey("cases.id"), index=True, nullable=False),
    Column("clue_id", String(80), nullable=False),
    Column("state", String(12), nullable=False),
    Column("source", String(16), nullable=False),
    Column("photo_id", String(36)),
    ForeignKeyConstraint(["case_id", "photo_id"], ["case_photos.case_id", "case_photos.id"]),
    CheckConstraint(
        "state IN ('support', 'counter', 'unknown', 'unreadable')", name="ck_case_observation_state"
    ),
    CheckConstraint("source IN ('farmer', 'photo_model')", name="ck_case_observation_source"),
)
case_candidates = Table(
    "case_candidates",
    metadata,
    Column("case_id", ForeignKey("cases.id"), primary_key=True),
    Column("candidate_id", String(80), primary_key=True),
    Column("rank", Integer, nullable=False),
    Column("decision", String(8), nullable=False),
    Column("gate_reason", Text),
    CheckConstraint("rank > 0", name="ck_case_candidate_rank"),
    CheckConstraint("decision IN ('shown', 'held')", name="ck_case_candidate_decision"),
)
case_confirmations = Table(
    "case_confirmations",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("case_id", ForeignKey("cases.id"), index=True, nullable=False),
    Column("candidate_id", String(80), nullable=False),
    Column("grade", String(20), nullable=False),
    Column("confirmed_at", DateTime(timezone=True), nullable=False),
    Column("note", Text, nullable=False),
    CheckConstraint(
        "grade IN ('farmer', 'extension_center', 'lab')", name="ck_case_confirmation_grade"
    ),
)
case_actions = Table(
    "case_actions",
    metadata,
    Column("case_id", ForeignKey("cases.id"), primary_key=True),
    Column("action_id", String(80), primary_key=True),
    Column("status", String(8), nullable=False),
    Column("version", Integer, nullable=False),
    CheckConstraint("status IN ('done', 'later', 'unsure')", name="ck_case_action_status"),
    CheckConstraint("version > 0", name="ck_case_action_version"),
)
case_action_changes = Table(
    "case_action_changes",
    metadata,
    Column("case_id", String(36), primary_key=True),
    Column("action_id", String(80), primary_key=True),
    Column("version", Integer, primary_key=True),
    Column("status", String(8), nullable=False),
    Column("changed_at", DateTime(timezone=True), nullable=False),
    ForeignKeyConstraint(
        ["case_id", "action_id"], ["case_actions.case_id", "case_actions.action_id"]
    ),
    CheckConstraint("status IN ('done', 'later', 'unsure')", name="ck_case_action_change_status"),
    CheckConstraint("version > 0", name="ck_case_action_change_version"),
)
case_followups = Table(
    "case_followups",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("case_id", ForeignKey("cases.id"), index=True, nullable=False),
    Column("observed_at", DateTime(timezone=True), nullable=False),
    Column("outcome", Text, nullable=False),
    Column("note", Text, nullable=False),
)

TABLES = (
    cases,
    case_photos,
    case_observations,
    case_candidates,
    case_confirmations,
    case_actions,
    case_action_changes,
    case_followups,
)


def upgrade():
    bind = op.get_bind()
    metadata.create_all(bind, tables=TABLES, checkfirst=False)
    if bind.dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

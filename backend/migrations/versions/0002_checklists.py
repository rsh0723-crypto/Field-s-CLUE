"""Separate checklists, persistent responses, and response history."""

from alembic import op
from sqlalchemy import (
    JSON,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "checklist_tasks",
        Column("id", String(36), primary_key=True),
        Column("farm_id", String(36), ForeignKey("farms.id"), nullable=False),
        Column("scope", String(160), nullable=False),
        Column("code", String(60), nullable=False),
        Column("status", String(20), nullable=False),
        Column("version", Integer, nullable=False),
        UniqueConstraint("farm_id", "scope"),
    )
    op.create_index("ix_checklist_tasks_farm_id", "checklist_tasks", ["farm_id"])
    op.create_table(
        "checklist_batches",
        Column("id", String(36), primary_key=True),
        Column("farm_id", String(36), ForeignKey("farms.id"), nullable=False),
        Column("digest", String(64), nullable=False),
        Column("generated_at", DateTime(timezone=True), nullable=False),
        Column("issued_at", DateTime(timezone=True), nullable=False),
        Column("payload", JSON, nullable=False),
        UniqueConstraint("farm_id", "digest"),
    )
    op.create_index("ix_checklist_batches_farm_id", "checklist_batches", ["farm_id"])
    op.create_table(
        "checklist_changes",
        Column("id", String(36), primary_key=True),
        Column("task_id", String(36), ForeignKey("checklist_tasks.id"), nullable=False),
        Column("status", String(20), nullable=False),
        Column("version", Integer, nullable=False),
        Column("changed_at", DateTime(timezone=True), nullable=False),
        Column("source", String(20), nullable=False),
    )
    op.create_index("ix_checklist_changes_task_id", "checklist_changes", ["task_id"])
    if op.get_bind().dialect.name == "postgresql":
        for table in ("checklist_tasks", "checklist_batches", "checklist_changes"):
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: downgrade 대신 검토한 백업 복구 절차를 사용하세요.")

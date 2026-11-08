"""Initial single-user records schema."""

from alembic import op
from sqlalchemy import Boolean, Column, Date, DateTime, ForeignKey, Integer, String, Text

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farms",
        Column("id", String(36), primary_key=True),
        Column("name", String(80), nullable=False),
        Column("crop", String(20), nullable=False),
        Column("planted_on", Date, nullable=False),
        Column("repeat_cropping", Boolean, nullable=False),
    )
    op.create_table(
        "records",
        Column("id", String(36), primary_key=True),
        Column("farm_id", String(36), ForeignKey("farms.id"), nullable=False),
        Column("recorded_on", Date, nullable=False),
        Column("kind", String(20), nullable=False),
        Column("notes", Text, nullable=False),
        Column("status", String(20), nullable=False),
        Column("version", Integer, nullable=False),
    )
    op.create_index("ix_records_farm_id", "records", ["farm_id"])
    op.create_table(
        "status_changes",
        Column("id", String(36), primary_key=True),
        Column("record_id", String(36), ForeignKey("records.id"), nullable=False),
        Column("status", String(20), nullable=False),
        Column("version", Integer, nullable=False),
        Column("changed_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_status_changes_record_id", "status_changes", ["record_id"])
    if op.get_bind().dialect.name == "postgresql":
        for table in ("farms", "records", "status_changes"):
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: downgrade 대신 검토한 백업 복구 절차를 사용하세요.")

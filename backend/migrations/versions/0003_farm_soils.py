"""Regional soil reference data, separate from checklist and field measurements."""

from alembic import op
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farm_soils",
        Column("farm_id", String(36), ForeignKey("farms.id"), primary_key=True),
        Column("region_code", String(10), nullable=False),
        Column("region_name", String(120), nullable=False),
        Column("drainage", JSON, nullable=False),
        Column("suitability", JSON, nullable=False),
        Column("imported_at", DateTime(timezone=True), nullable=False),
        Column("version", Integer, nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "farm_soils" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: downgrade 대신 검토한 백업 복구 절차를 사용하세요.")

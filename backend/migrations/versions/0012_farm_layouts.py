"""Keep every version of the farmer's decorative crop-zone layout; adds one table only."""

from alembic import op
from sqlalchemy import (
    JSON,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
)

revision = "0012_farm_layouts"
down_revision = "0011_reference_sources"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farm_layouts",
        Column("id", String(36), primary_key=True),
        Column("farm_id", String(36), ForeignKey("farms.id"), nullable=False),
        Column("version", Integer, nullable=False),
        Column("columns", Integer, nullable=False),
        Column("rows", Integer, nullable=False),
        Column("zones", JSON, nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
        UniqueConstraint("farm_id", "version", name="uq_farm_layout_version"),
        CheckConstraint("version > 0", name="ck_farm_layout_version"),
        CheckConstraint("columns BETWEEN 1 AND 64", name="ck_farm_layout_columns"),
        CheckConstraint("rows BETWEEN 1 AND 64", name="ck_farm_layout_rows"),
    )
    op.create_index("ix_farm_layouts_farm_id", "farm_layouts", ["farm_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "farm_layouts" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

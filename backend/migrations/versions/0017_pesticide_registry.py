"""Store operator-fetched pesticide registration lists (농약안전정보시스템 SVC01) as snapshots.

One row per crop and disease query, with the time it was fetched. The app shows the latest
snapshot as it is; nothing is chosen or generated from it. Existing data is not touched.
"""

from alembic import op
from sqlalchemy import JSON, Column, DateTime, Integer, String

revision = "0017_pesticide_registry"
down_revision = "0016_case_weather"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "pesticide_registry_snapshots",
        Column("id", String(36), primary_key=True),
        Column("crop", String(40), nullable=False),
        Column("disease", String(80), nullable=False),
        Column("fetched_at", DateTime(timezone=True), nullable=False),
        Column("total_count", Integer, nullable=False),
        Column("excluded_count", Integer, nullable=False),
        Column("rows", JSON, nullable=False),
        Column("source", String(40), nullable=False),
    )
    op.create_index("ix_pesticide_registry_snapshots_query", "pesticide_registry_snapshots",
                    ["crop", "disease", "fetched_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "pesticide_registry_snapshots" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

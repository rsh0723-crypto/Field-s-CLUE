"""Keep the stored forecast summary next to a symptom case, as it was when the case was saved.

Adds one table. It records which stored forecast the farm had at that moment; it is not an
observation of past weather and not an official prediction. Existing data is not touched.
"""

from alembic import op
from sqlalchemy import JSON, Column, DateTime, ForeignKey, Integer, String

revision = "0016_case_weather"
down_revision = "0015_visitor_farms"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "case_weather_snapshots",
        Column("id", String(36), primary_key=True),
        Column("case_id", String(36), ForeignKey("cases.id"), nullable=False),
        Column("captured_at", DateTime(timezone=True), nullable=False),
        Column("grid_nx", Integer),
        Column("grid_ny", Integer),
        Column("issued_at", DateTime(timezone=True)),
        Column("payload", JSON, nullable=False),
    )
    op.create_index("ix_case_weather_snapshots_case_id", "case_weather_snapshots", ["case_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "case_weather_snapshots" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

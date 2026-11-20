"""Track synthetic demo ownership without changing existing data tables."""

from alembic import op
from sqlalchemy import JSON, Column, String

revision = "0009_demo_seed_rows"
down_revision = "0008_action_display_policies"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "demo_seed_rows",
        Column("table_name", String(80), primary_key=True),
        Column("row_key", String(240), primary_key=True),
        Column("seed", String(40), nullable=False),
        Column("primary_key", JSON, nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "demo_seed_rows" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

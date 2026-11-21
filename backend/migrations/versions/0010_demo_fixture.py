"""Track synthetic demo rows separately from real records."""

from alembic import op
from sqlalchemy import Column, String

revision = "0010_demo_fixture"
down_revision = "0009_demo_access"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "demo_seed_rows",
        Column("seed_key", String(40), primary_key=True),
        Column("table_name", String(80), primary_key=True),
        Column("row_key", String(240), primary_key=True),
        Column("entity_id", String(80)),
        Column("fingerprint", String(64), nullable=False),
    )
    op.create_index("ix_demo_seed_rows_entity_id", "demo_seed_rows", ["entity_id"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "demo_seed_rows" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

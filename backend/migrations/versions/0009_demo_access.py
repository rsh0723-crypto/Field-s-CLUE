"""Add submission demo sessions and persistent usage budgets without changing farm data."""

from alembic import op
from sqlalchemy import BigInteger, CheckConstraint, Column, DateTime, Integer, String

revision = "0009_demo_access"
down_revision = "0008_action_display_policies"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "demo_sessions",
        Column("token_hash", String(64), primary_key=True),
        Column("role", String(12), nullable=False),
        Column("credential_version", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        CheckConstraint("role IN ('admin','reviewer')", name="ck_demo_session_role"),
    )
    op.create_index("ix_demo_sessions_expires_at", "demo_sessions", ["expires_at"])
    op.create_table(
        "demo_usage_counters",
        Column("scope", String(40), primary_key=True),
        Column("window_start", BigInteger, primary_key=True),
        Column("count", Integer, nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        CheckConstraint("count >= 0", name="ck_demo_usage_count"),
    )
    op.create_index("ix_demo_usage_counters_expires_at", "demo_usage_counters", ["expires_at"])
    if op.get_bind().dialect.name == "postgresql":
        for table in ("demo_sessions", "demo_usage_counters"):
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

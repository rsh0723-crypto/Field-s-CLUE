"""Visitor farms: each visitor session owns the farms it creates; shared demo farms stay shared.

Adds `visitor_farms` (farm -> owning visitor). A farm without a row is a shared demo farm, so
every existing farm stays shared and the `farms` table is unchanged. Recreates the short-lived
`demo_sessions` table with a visitor role: existing login sessions end and people log in again.
Farm, record, checklist and soil data are not touched.
"""

from alembic import op
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, String

revision = "0015_visitor_farms"
down_revision = "0014_reference_retired"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "visitor_farms",
        Column("farm_id", String(36), ForeignKey("farms.id"), primary_key=True),
        Column("visitor_id", String(32), nullable=False),
        Column("created_at", DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_visitor_farms_visitor_id", "visitor_farms", ["visitor_id"])

    op.drop_index("ix_demo_sessions_expires_at", table_name="demo_sessions")
    op.drop_table("demo_sessions")
    op.create_table(
        "demo_sessions",
        Column("token_hash", String(64), primary_key=True),
        Column("role", String(12), nullable=False),
        Column("credential_version", String(64), nullable=False),
        Column("expires_at", DateTime(timezone=True), nullable=False),
        Column("visitor_id", String(32)),
        Column("nickname", String(24)),
        CheckConstraint("role IN ('admin','reviewer','visitor')", name="ck_demo_session_role"),
        CheckConstraint(
            "role <> 'visitor' OR visitor_id IS NOT NULL", name="ck_demo_session_visitor"
        ),
    )
    op.create_index("ix_demo_sessions_expires_at", "demo_sessions", ["expires_at"])
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "demo_sessions" ENABLE ROW LEVEL SECURITY')
        op.execute('ALTER TABLE "visitor_farms" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

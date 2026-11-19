"""Classify action versions for reviewed display."""

from alembic import op
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, String

revision = "0008_action_display_policies"
down_revision = "0007_farm_locations"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "kb_action_display_policies",
        Column("action_id", String(80), ForeignKey("kb_entities.id"), primary_key=True),
        Column("entity_version", Integer, primary_key=True),
        Column("kind", String(12), nullable=False),
        CheckConstraint("entity_version > 0", name="ck_kb_action_display_version"),
        CheckConstraint("kind IN ('general', 'pesticide')", name="ck_kb_action_display_kind"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "kb_action_display_policies" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

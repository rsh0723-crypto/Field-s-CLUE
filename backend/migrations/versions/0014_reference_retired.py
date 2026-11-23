"""Let an official reference source be retired (hidden from search) without deleting it."""

from alembic import op
from sqlalchemy import Column, DateTime, Text

revision = "0014_reference_retired"
down_revision = "0013_photo_parts"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("kb_reference_sources") as batch:
        batch.add_column(Column("retired_at", DateTime(timezone=True)))
        batch.add_column(Column("retired_reason", Text))


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

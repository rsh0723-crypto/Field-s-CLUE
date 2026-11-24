"""Farmers: a nickname with a 4-digit number, so a person can come back to the same farms.

Adds one table. The number is stored only as a salted PBKDF2 hash; repeated wrong numbers lock
the nickname for a while. Existing sessions and farms are not touched (farms of earlier one-time
visitors simply stay with their old random id).
"""

from alembic import op
from sqlalchemy import Column, DateTime, Integer, String

revision = "0018_farmers"
down_revision = "0017_pesticide_registry"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farmers",
        Column("id", String(36), primary_key=True),
        Column("nickname", String(24), nullable=False),
        Column("nickname_key", String(48), nullable=False, unique=True),
        Column("pin_hash", String(200), nullable=False),
        Column("failed_count", Integer, nullable=False, server_default="0"),
        Column("locked_until", DateTime(timezone=True)),
        Column("created_at", DateTime(timezone=True), nullable=False),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "farmers" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

"""Mark official sources kept for reading; adds one table and changes no existing rows."""

from alembic import op
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, String, Text

revision = "0011_reference_sources"
down_revision = "0010_demo_fixture"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "kb_reference_sources",
        Column("source_id", String(80), ForeignKey("kb_sources.id"), primary_key=True),
        Column("crop", String(20), nullable=False),
        Column("topic", String(40), nullable=False),
        Column("acquisition", String(20), nullable=False),
        Column("acquisition_note", Text, nullable=False),
        Column("collected_at", DateTime(timezone=True)),
        Column("source_date", String(80)),
        Column("license_status", String(12), nullable=False),
        Column("content_sha256", String(64), nullable=False, unique=True),
        Column("loaded_at", DateTime(timezone=True), nullable=False),
        CheckConstraint(
            "acquisition IN ('saved_copy', 'web_capture', 'file_download', 'api_response')",
            name="ck_kb_reference_acquisition",
        ),
        CheckConstraint(
            "license_status IN ('confirmed', 'unconfirmed')", name="ck_kb_reference_license"
        ),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "kb_reference_sources" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

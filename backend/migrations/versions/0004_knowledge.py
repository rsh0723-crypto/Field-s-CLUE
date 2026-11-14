"""Versioned source documents and immutable citation passages."""

from alembic import op
from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "knowledge_documents",
        Column("id", String(36), primary_key=True),
        Column("source_key", String(64), nullable=False),
        Column("content_hash", String(64), nullable=False),
        Column("title", String(200), nullable=False),
        Column("source_url", String(2048), nullable=False),
        Column("publisher", String(120), nullable=False),
        Column("source_kind", String(30), nullable=False),
        Column("crop", String(20), nullable=False),
        Column("disease", String(60), nullable=False),
        Column("published_on", Date, nullable=True),
        Column("imported_at", DateTime(timezone=True), nullable=False),
        Column("rights_note", Text, nullable=False),
        Column("active", Boolean, nullable=False),
        UniqueConstraint("source_key", "content_hash"),
    )
    op.create_index("ix_knowledge_documents_source_key", "knowledge_documents", ["source_key"])
    op.create_index(
        "uq_knowledge_active_source",
        "knowledge_documents",
        ["source_key"],
        unique=True,
        sqlite_where=text("active"),
        postgresql_where=text("active"),
    )
    op.create_table(
        "knowledge_passages",
        Column("id", String(36), primary_key=True),
        Column("document_id", String(36), ForeignKey("knowledge_documents.id"), nullable=False),
        Column("ordinal", Integer, nullable=False),
        Column("section", String(120), nullable=False),
        Column("locator", String(200), nullable=False),
        Column("content", Text, nullable=False),
        Column("terms", JSON, nullable=False),
        UniqueConstraint("document_id", "ordinal"),
    )
    op.create_index("ix_knowledge_passages_document_id", "knowledge_passages", ["document_id"])
    if op.get_bind().dialect.name == "postgresql":
        for table in ("knowledge_documents", "knowledge_passages"):
            op.execute(f'ALTER TABLE "{table}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: downgrade 대신 검토한 백업 복구 절차를 사용하세요.")

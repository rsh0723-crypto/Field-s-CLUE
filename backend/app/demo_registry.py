"""Explicit ownership markers keep synthetic fixtures out of real decision inputs."""

from sqlalchemy import Column, String, Table, exists, select

from app.models import Base

seed_rows = Table(
    "demo_seed_rows",
    Base.metadata,
    Column("seed_key", String(40), primary_key=True),
    Column("table_name", String(80), primary_key=True),
    Column("row_key", String(240), primary_key=True),
    Column("entity_id", String(80), index=True),
    Column("fingerprint", String(64), nullable=False),
)


def seeded(table_name, column):
    return exists(
        select(1).where(
            seed_rows.c.table_name == table_name,
            seed_rows.c.entity_id == column,
        )
    )


def is_seeded(connection, table_name, identity):
    return bool(connection.scalar(select(seeded(table_name, str(identity)))))

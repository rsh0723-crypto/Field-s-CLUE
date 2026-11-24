"""Farms: the planting date becomes optional.

The farm form no longer asks for it (2026-11-24 user decision); nothing computes with it yet.
Existing values stay as they are.
"""

from alembic import op
from sqlalchemy import Date

revision = "0019_planted_on_optional"
down_revision = "0018_farmers"
branch_labels = None
depends_on = None


def _alter(nullable: bool):
    if op.get_bind().dialect.name != "sqlite":
        op.alter_column("farms", "planted_on", existing_type=Date(), nullable=nullable)
        return
    # SQLite rebuilds the table; foreign keys must be off for that, which needs no open transaction.
    with op.get_context().autocommit_block():
        op.execute("PRAGMA foreign_keys=OFF")
        with op.batch_alter_table("farms") as batch:
            batch.alter_column("planted_on", existing_type=Date(), nullable=nullable)
        op.execute("PRAGMA foreign_keys=ON")


def upgrade():
    _alter(True)


def downgrade():
    op.execute("UPDATE farms SET planted_on = CURRENT_DATE WHERE planted_on IS NULL")
    _alter(False)

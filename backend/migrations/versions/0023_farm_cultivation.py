"""Farm cultivation type (노지재배 | 시설재배) for fertilizer guidance; no row means 노지재배.

A table beside farms (not a farms column), so older databases still read farms unchanged.
"""

import sqlalchemy as sa
from alembic import op

revision = "0023_farm_cultivation"
down_revision = "0022_soil_test_prescription"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farm_cultivations",
        sa.Column("farm_id", sa.String(36), sa.ForeignKey("farms.id"), primary_key=True),
        sa.Column("cultivation", sa.String(12), nullable=False),
    )


def downgrade():
    op.drop_table("farm_cultivations")

"""Soil tests keep the parcel's fertilizer prescription (docs/soil-fertilizer.md)."""

import sqlalchemy as sa
from alembic import op

revision = "0022_soil_test_prescription"
down_revision = "0021_fertilizer"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("farm_soil_tests", sa.Column("prescription", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("farm_soil_tests") as batch:
        batch.drop_column("prescription")

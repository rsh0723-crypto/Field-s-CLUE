"""Fertilizer guidance: the farm's confirmed lot, its soil tests, cached standard amounts.

docs/soil-fertilizer.md. The parcel number (PNU) stays server-side and is removed with the lot.
"""

import sqlalchemy as sa
from alembic import op

revision = "0021_fertilizer"
down_revision = "0020_case_request_id"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farm_parcels",
        sa.Column("farm_id", sa.String(36), sa.ForeignKey("farms.id"), primary_key=True),
        sa.Column("pnu", sa.String(19), nullable=False),
        sa.Column("jibun", sa.String(200), nullable=False),
        sa.Column("consented_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.CheckConstraint("version > 0", name="ck_farm_parcels_version"),
    )
    op.create_table(
        "farm_soil_tests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("farm_id", sa.String(36), sa.ForeignKey("farms.id"), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("exams", sa.JSON(), nullable=False),
    )
    op.create_index("ix_farm_soil_tests_farm_id", "farm_soil_tests", ["farm_id"])
    op.create_table(
        "fertilizer_standards",
        sa.Column("crop_code", sa.String(5), primary_key=True),
        sa.Column("crop_name", sa.String(80), nullable=False),
        sa.Column("amounts", sa.JSON(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("fertilizer_standards")
    op.drop_index("ix_farm_soil_tests_farm_id", table_name="farm_soil_tests")
    op.drop_table("farm_soil_tests")
    op.drop_table("farm_parcels")

"""Store server-only coordinates and the derived forecast grid per farm."""

from alembic import op
from sqlalchemy import CheckConstraint, Column, Float, ForeignKey, Integer, String

revision = "0007_farm_locations"
down_revision = "0006_weather_alerts"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "farm_locations",
        Column("farm_id", String(36), ForeignKey("farms.id"), primary_key=True),
        Column("latitude", Float, nullable=False),
        Column("longitude", Float, nullable=False),
        Column("grid_nx", Integer, nullable=False),
        Column("grid_ny", Integer, nullable=False),
        Column("version", Integer, nullable=False),
        CheckConstraint("latitude > -90 AND latitude < 90", name="ck_farm_location_latitude"),
        CheckConstraint("longitude BETWEEN -180 AND 180", name="ck_farm_location_longitude"),
        CheckConstraint("grid_nx BETWEEN 1 AND 149", name="ck_farm_location_nx"),
        CheckConstraint("grid_ny BETWEEN 1 AND 253", name="ck_farm_location_ny"),
        CheckConstraint("version > 0", name="ck_farm_location_version"),
    )
    if op.get_bind().dialect.name == "postgresql":
        op.execute('ALTER TABLE "farm_locations" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

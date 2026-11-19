"""Store forecast releases, rain events and the farm alert inbox."""

from alembic import op
from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    MetaData,
    String,
    Table,
    UniqueConstraint,
    false,
)

revision = "0006_weather_alerts"
down_revision = "0005_cases"
branch_labels = None
depends_on = None

metadata = MetaData()
Table("farms", metadata, Column("id", String(36), primary_key=True))
forecast_releases = Table(
    "forecast_releases",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("grid_nx", Integer, nullable=False),
    Column("grid_ny", Integer, nullable=False),
    Column("issued_at", DateTime(timezone=True), nullable=False),
    Column("fetched_at", DateTime(timezone=True), nullable=False),
    Column("payload_digest", String(64), nullable=False),
    Column("summary", JSON, nullable=False),
    UniqueConstraint("grid_nx", "grid_ny", "issued_at"),
)
rain_events = Table(
    "rain_events",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("grid_nx", Integer, nullable=False),
    Column("grid_ny", Integer, nullable=False),
    Column("start_at", DateTime(timezone=True), nullable=False),
    Column("end_at", DateTime(timezone=True), nullable=False),
    Column("first_release_id", ForeignKey("forecast_releases.id"), nullable=False),
    Column("last_release_id", ForeignKey("forecast_releases.id"), nullable=False),
    Column("status", String(12), nullable=False),
    Column("rain_times", JSON, nullable=False),
    CheckConstraint("status IN ('forecast', 'passed', 'cancelled')", name="ck_rain_event_status"),
    CheckConstraint("start_at <= end_at", name="ck_rain_event_bounds"),
)
alerts = Table(
    "alerts",
    metadata,
    Column("id", String(36), primary_key=True),
    Column("farm_id", ForeignKey("farms.id"), nullable=False),
    Column("type", String(12), nullable=False),
    Column("basis", String(16), nullable=False),
    Column("event_id", ForeignKey("rain_events.id")),
    Column("dedup_key", String(80), nullable=False),
    Column("rule_version", String(24), nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("updated_at", DateTime(timezone=True), nullable=False),
    Column("available_at", DateTime(timezone=True), nullable=False),
    Column("delivered_at", DateTime(timezone=True)),
    Column("response", String(12)),
    Column("version", Integer, nullable=False),
    Column("official_prediction", Boolean, nullable=False, server_default=false()),
    Column("payload", JSON, nullable=False),
    UniqueConstraint("farm_id", "type", "dedup_key"),
    CheckConstraint("type IN ('regional', 'event', 'farm')", name="ck_alert_type"),
    CheckConstraint("basis IN ('forecast', 'confirmed_case', 'own_record')", name="ck_alert_basis"),
    CheckConstraint("response IN ('needed', 'not_needed')", name="ck_alert_response"),
    CheckConstraint("type <> 'event' OR event_id IS NOT NULL", name="ck_alert_event"),
    CheckConstraint("version > 0", name="ck_alert_version"),
)
farm_settings = Table(
    "farm_settings",
    metadata,
    Column("farm_id", ForeignKey("farms.id"), primary_key=True),
    Column("own_record_alerts", Boolean, nullable=False, server_default=false()),
    Column("quiet_hours", JSON),
    Column("version", Integer, nullable=False, server_default="1"),
    CheckConstraint("version > 0", name="ck_farm_settings_version"),
)

TABLES = (forecast_releases, rain_events, alerts, farm_settings)


def upgrade():
    bind = op.get_bind()
    metadata.create_all(bind, tables=TABLES, checkfirst=False)
    if bind.dialect.name == "postgresql":
        for table in TABLES:
            op.execute(f'ALTER TABLE "{table.name}" ENABLE ROW LEVEL SECURITY')


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

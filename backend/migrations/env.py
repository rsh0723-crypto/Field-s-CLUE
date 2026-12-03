from alembic import context

from app.cases import models as case_models  # noqa: F401 - register case tables
from app.config import Settings
from app.database import database_engine
from app.demo_access import (  # noqa: F401 - register demo protection tables
    counters,
    farmers,  # noqa: F401 - register returning visitors
    sessions,
)
from app.demo_registry import seed_rows  # noqa: F401 - register fixture ownership
from app.farm_layout import farm_layouts  # noqa: F401 - register farm layout versions
from app.farm_location import farm_locations  # noqa: F401 - register farm location table
from app.fertilizer import farm_parcels  # noqa: F401 - register fertilizer tables
from app.knowledge.models import metadata
from app.pesticide_registry import snapshots  # noqa: F401 - register pesticide snapshots
from app.weather import models as weather_models  # noqa: F401 - register weather tables

# The URL is deliberately not interpolated by ConfigParser or printed.
engine = database_engine(Settings().database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()

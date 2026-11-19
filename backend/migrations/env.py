from alembic import context

from app.config import Settings
from app.database import database_engine
from app.knowledge.models import metadata

# The URL is deliberately not interpolated by ConfigParser or printed.
engine = database_engine(Settings().database_url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=metadata)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()

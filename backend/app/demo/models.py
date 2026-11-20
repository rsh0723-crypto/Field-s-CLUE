from sqlalchemy import JSON, Column, String, Table, select

from app.models import Base

demo_seed_rows = Table(
    "demo_seed_rows",
    Base.metadata,
    Column("table_name", String(80), primary_key=True),
    Column("row_key", String(240), primary_key=True),
    Column("seed", String(40), nullable=False),
    Column("primary_key", JSON, nullable=False),
)


def non_demo_farm(farm_column):
    """Shared exclusion for evidence, evaluation and future training queries.

    Exclude the entire registered farm, including later demo interactions.
    Farm primary keys are stored verbatim in row_key (composite keys use JSON).
    """
    return ~farm_column.in_(
        select(demo_seed_rows.c.row_key).where(demo_seed_rows.c.table_name == "farms")
    )

"""Cases: the client's request id, so a repeated symptom save (retry, double tap) saves once.

Nullable: older cases and callers without an id keep working. Unique per farm.
"""

import sqlalchemy as sa
from alembic import op

revision = "0020_case_request_id"
down_revision = "0019_planted_on_optional"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("cases", sa.Column("client_request_id", sa.String(36), nullable=True))
    op.create_index("uq_cases_farm_request", "cases", ["farm_id", "client_request_id"],
                    unique=True)


def downgrade():
    op.drop_index("uq_cases_farm_request", table_name="cases")
    with op.batch_alter_table("cases") as batch:
        batch.drop_column("client_request_id")

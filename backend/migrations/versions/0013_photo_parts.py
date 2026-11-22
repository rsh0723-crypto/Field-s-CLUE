"""Add plain plant-part entities so photos can be filed by part; adds rows only.

Parts are anatomy labels, not disease knowledge. Existing rows with these IDs are left alone.
"""

from alembic import op
from sqlalchemy import Integer, String, Text, column, select, table

revision = "0013_photo_parts"
down_revision = "0012_farm_layouts"
branch_labels = None
depends_on = None

PARTS = (
    ("PART_FRUIT", "과실"),
    ("PART_LEAF", "잎"),
    ("PART_STEM", "줄기"),
    ("PART_ROOT", "뿌리·지제부"),
    ("PART_FLOWER", "꽃"),
    ("PART_OTHER", "기타 부위"),
)

entities = table(
    "kb_entities",
    column("id", String), column("kind", String), column("label", String),
    column("description", Text), column("version", Integer),
)


def upgrade():
    bind = op.get_bind()
    existing = set(bind.scalars(select(entities.c.id).where(
        entities.c.id.in_([part_id for part_id, _ in PARTS])
    )))
    rows = [
        {"id": part_id, "kind": "part", "label": label,
         "description": "사진 분류용 식물 부위", "version": 1}
        for part_id, label in PARTS if part_id not in existing
    ]
    if rows:
        op.bulk_insert(entities, rows)


def downgrade():
    raise RuntimeError("데이터 보호: 검토한 백업 복구 절차를 사용하세요.")

"""Photo storage location and the plain part list used to file photos."""

from pathlib import Path

from sqlalchemy import select
from test_checklists import farm
from test_records import connect

from app.database import database_engine
from app.knowledge.models import entities
from app.photos import routes


def test_upload_root_follows_the_persistent_disk_setting(monkeypatch, tmp_path):
    monkeypatch.setenv("PHOTO_UPLOAD_DIR", str(tmp_path))
    assert routes._upload_root() == Path(tmp_path) / "case-photos"
    monkeypatch.delenv("PHOTO_UPLOAD_DIR")
    assert routes._upload_root().parts[-2:] == ("uploads", "case-photos")


def test_migration_adds_plain_parts_for_photo_filing(app_url):
    with database_engine(app_url).connect() as connection:
        parts = dict(connection.execute(
            select(entities.c.id, entities.c.label).where(entities.c.kind == "part")
        ).all())
    assert parts["PART_FRUIT"] == "과실" and parts["PART_LEAF"] == "잎"
    assert len([key for key in parts if key.startswith("PART_")]) == 6
    with connect(app_url) as client:
        fid = farm(client)
        options = client.get(f"/farms/{fid}/cases/photo-options").json()
    assert {"id": "PART_FRUIT", "label": "과실"} in options["parts"]

import hashlib
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

from PIL import Image, PngImagePlugin
from sqlalchemy import insert, select
from test_checklists import farm
from test_records import connect

from app.cases.models import case_observations, case_photos, cases
from app.database import database_engine
from app.knowledge.models import entities
from app.photos import routes

PART = "PART_SYN_1"
CLUE = "CLUE_SYN_1"


def synthetic_jpeg():
    exif = Image.Exif()
    exif[274] = 6
    exif[34853] = {1: "N", 2: (1.0, 2.0, 3.0), 3: "E", 4: (4.0, 5.0, 6.0)}
    with BytesIO() as stream, Image.new("RGB", (18, 12), "green") as image:
        image.save(stream, format="JPEG", exif=exif)
        return stream.getvalue()


def synthetic_png():
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text("location", "synthetic metadata")
    with BytesIO() as stream, Image.new("RGBA", (16, 16), "green") as image:
        image.save(stream, format="PNG", pnginfo=metadata)
        return stream.getvalue()


def case_paths(client, engine):
    farm_id = farm(client)
    other_farm = farm(client, "Synthetic second farm")
    case_id, other_case = str(uuid4()), str(uuid4())
    with engine.begin() as connection:
        connection.execute(
            insert(entities),
            [
                {
                    "id": PART,
                    "kind": "part",
                    "label": "Synthetic part",
                    "description": "",
                    "version": 1,
                },
                {
                    "id": CLUE,
                    "kind": "clue",
                    "label": "Synthetic clue",
                    "description": "",
                    "version": 1,
                },
            ],
        )
        connection.execute(
            insert(cases),
            [
                {
                    "id": key,
                    "farm_id": owner,
                    "season": "SYN_1",
                    "status": "SYN_OPEN",
                    "opened_at": datetime(2026, 1, 1, tzinfo=UTC),
                }
                for key, owner in ((case_id, farm_id), (other_case, other_farm))
            ],
        )
    return f"/farms/{farm_id}/cases/{case_id}", f"/farms/{other_farm}/cases/{other_case}"


def upload(client, base, contents, content_type="image/jpeg", part=PART):
    return client.post(
        f"{base}/photos",
        params={"part_entity_id": part, "quality": "retake"},
        content=contents,
        headers={"Content-Type": content_type},
    )


def test_register_case_then_attach_photo(app_url, tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "UPLOAD_ROOT", tmp_path)
    monkeypatch.setattr(routes, "OPTION_PAGE_SIZE", 1)
    engine = database_engine(app_url)
    registration_id = str(uuid4())
    with connect(app_url) as client:
        existing, other = case_paths(client, engine)
        path = existing.rsplit("/", 1)[0]
        other_path = other.rsplit("/", 1)[0]
        payload = {"registration_id": registration_id, "season": "  SYN_2  "}

        def register(_):
            return client.post(path, json=payload)

        with ThreadPoolExecutor(max_workers=2) as pool:
            created, retry = pool.map(register, range(2))
        assert created.status_code == retry.status_code == 201
        assert created.json() == retry.json()
        assert created.json()["id"] == registration_id
        assert created.json()["opened_at"].endswith("Z")
        assert client.get(f"{path}/photo-options").json()["cases"] == [created.json()]
        assert registration_id not in client.get(f"{other_path}/photo-options").text
        assert client.post(other_path, json=payload).status_code == 409
        assert client.post(path, json=payload | {"season": "SYN_3"}).status_code == 409
        assert client.post(f"/farms/{uuid4()}/cases", json=payload).status_code == 404
        for season in (" ", "SYN\n2", "A" * 33):
            assert client.post(path, json=payload | {"season": season}).status_code == 422
        assert client.post(path, json=payload | {"status": "closed"}).status_code == 422
        with engine.begin() as connection:
            row = connection.execute(select(cases).where(cases.c.id == registration_id)).one()
            assert row.season == "SYN_2"
            assert row.status == "open"
            assert row.rule_version is row.kb_version is None
        assert upload(client, f"{path}/{registration_id}", synthetic_jpeg()).status_code == 201
    engine.dispose()


def test_photo_options_scope_and_pagination(app_url, monkeypatch):
    monkeypatch.setattr(routes, "OPTION_PAGE_SIZE", 1)
    engine = database_engine(app_url)
    with connect(app_url) as client:
        base, other = case_paths(client, engine)
        farm_path, case_id = base.rsplit("/cases/", 1)
        _, other_case_id = other.rsplit("/cases/", 1)
        newest = str(uuid4())
        with engine.begin() as connection:
            connection.execute(
                insert(cases).values(
                    id=newest,
                    farm_id=farm_path.rsplit("/", 1)[1],
                    season="SYN_2",
                    status="SYN_OPEN",
                    opened_at=datetime(2026, 2, 1, tzinfo=UTC),
                )
            )
        path = f"{farm_path}/cases/photo-options"
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == {
            "cases": [{"id": newest, "opened_at": "2026-02-01T00:00:00Z"}],
            "parts": [{"id": PART, "label": "Synthetic part"}],
            "more_cases": True,
            # 0013 adds plain parts (과실·잎 …); they sort after the synthetic label.
            "more_parts": True,
        }
        second = client.get(path, params={"case_offset": 1}).json()
        assert second["cases"] == [{"id": case_id, "opened_at": "2026-01-01T00:00:00Z"}]
        assert second["more_cases"] is False
        assert other_case_id not in response.text
        assert client.get(path, params={"case_offset": -1}).status_code == 422
        assert client.get(f"/farms/{uuid4()}/cases/photo-options").status_code == 404
    engine.dispose()


def test_same_upload_id_replays_only_the_same_case_and_photo(app_url, tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "UPLOAD_ROOT", tmp_path)
    engine = database_engine(app_url)
    upload_id = uuid4()
    image = synthetic_jpeg()
    with connect(app_url) as client:
        base, other = case_paths(client, engine)
        params = {"part_entity_id": PART, "quality": "ok", "upload_id": str(upload_id)}
        headers = {"Content-Type": "image/jpeg"}

        def submit(_):
            return client.post(f"{base}/photos", params=params, content=image, headers=headers)

        with ThreadPoolExecutor(max_workers=2) as pool:
            stored, replay = pool.map(submit, range(2))
        assert stored.status_code == replay.status_code == 201
        assert stored.json() == replay.json()
        assert stored.json()["id"] == str(upload_id)
        changed = client.post(
            f"{base}/photos",
            params=params | {"quality": "unreadable"},
            content=image,
            headers=headers,
        )
        assert changed.status_code == 409
        changed_bytes = client.post(
            f"{base}/photos",
            params=params,
            content=synthetic_png(),
            headers={"Content-Type": "image/png"},
        )
        assert changed_bytes.status_code == 409
        assert (
            client.post(
                f"{other}/photos",
                params=params,
                content=image,
                headers=headers,
            ).status_code
            == 409
        )
        with engine.connect() as connection:
            assert len(connection.execute(select(case_photos.c.id)).all()) == 1
        assert list(tmp_path.glob("*.jpg")) == [tmp_path / f"{upload_id}.jpg"]
    engine.dispose()


def test_gps_removed_hash_quality_observation_and_delete(app_url, tmp_path, monkeypatch):
    root = tmp_path / "uploads"
    monkeypatch.setattr(routes, "UPLOAD_ROOT", root)
    raw = synthetic_jpeg()
    with Image.open(BytesIO(raw)) as source:
        assert source.getexif().get_ifd(34853)[1] == "N"

    engine = database_engine(app_url)
    with connect(app_url) as client:
        base, other = case_paths(client, engine)
        result = upload(client, base, raw)
        assert result.status_code == 201
        photo = result.json()
        assert photo["quality"] == "retake" and photo["exif_stripped"]
        assert "stored_path" not in photo
        path = root / f"{photo['id']}.jpg"
        stored = path.read_bytes()
        assert stored != raw
        assert hashlib.sha256(stored).hexdigest() == photo["sha256"]
        with Image.open(BytesIO(stored)) as saved:
            assert saved.size == (12, 18)
            assert not saved.getexif()
            assert "exif" not in saved.info
        with engine.connect() as connection:
            assert connection.execute(select(case_photos.c.sha256)).scalar_one() == photo["sha256"]

        answer = {"clue_id": CLUE, "state": "support", "photo_id": photo["id"]}
        assert client.post(f"{other}/observations", json=answer).status_code == 404
        observation = client.post(f"{base}/observations", json=answer)
        assert observation.status_code == 201
        assert observation.json()["source"] == "farmer"

        assert client.delete(f"{other}/photos/{photo['id']}").status_code == 404
        assert client.delete(f"{base}/photos/{photo['id']}").status_code == 204
        assert not path.exists()
        with engine.connect() as connection:
            assert connection.execute(select(case_photos)).first() is None
            kept = connection.execute(select(case_observations)).one()
            assert (kept.state, kept.source, kept.photo_id) == ("support", "farmer", None)
    engine.dispose()


def test_format_size_and_entity_errors_leave_no_files(app_url, tmp_path, monkeypatch):
    root = tmp_path / "uploads"
    monkeypatch.setattr(routes, "UPLOAD_ROOT", root)
    engine = database_engine(app_url)
    with connect(app_url) as client:
        base, _ = case_paths(client, engine)
        png = synthetic_png()
        assert upload(client, base, png, "application/octet-stream").status_code == 415
        assert upload(client, base, png).status_code == 422
        assert upload(client, base, b"damaged", "image/jpeg").status_code == 422
        assert upload(client, base, png, "image/png", part=CLUE).status_code == 422
        with monkeypatch.context() as limit:
            limit.setattr(routes, "MAX_UPLOAD_BYTES", 10)
            assert upload(client, base, png, "image/png").status_code == 413
        assert not root.exists()
        result = upload(client, base, png, "image/png")
        assert result.status_code == 201
        with Image.open(root / f"{result.json()['id']}.jpg") as saved:
            assert saved.format == "JPEG"
            assert "location" not in saved.info
    engine.dispose()

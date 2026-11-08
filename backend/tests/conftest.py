import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config


@pytest.fixture
def app_url(tmp_path, monkeypatch):
    # PostgreSQL CI must point at a dedicated disposable database.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.sqlite3'}"
    monkeypatch.setenv("DATABASE_URL", url)
    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
    command.upgrade(config, "head")  # repeat migrations are safe
    return url

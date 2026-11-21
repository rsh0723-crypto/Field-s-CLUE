"""Two branches that add the same migration number must not both reach main unnoticed."""

from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory

BACKEND = Path(__file__).resolve().parents[1]


def test_migrations_have_one_head_and_unique_numbers():
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    script = ScriptDirectory.from_config(config)
    heads = script.get_heads()
    assert len(heads) == 1, f"Alembic head가 여러 개입니다: {sorted(heads)}"
    files = (BACKEND / "migrations/versions").glob("[0-9][0-9][0-9][0-9]_*.py")
    numbers = [path.name[:4] for path in files]
    assert len(numbers) == len(set(numbers)), "같은 마이그레이션 번호가 두 개 있습니다."

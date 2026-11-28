import os
from pathlib import Path

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from nova.config import Settings
from nova.db.session import create_engine, init_db


@pytest.fixture(autouse=True)
def _clean_nova_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep the developer's own NOVA_* variables from leaking into tests."""
    for name in [name for name in os.environ if name.startswith("NOVA_")]:
        monkeypatch.delenv(name)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    """Settings that store everything under a temporary directory and ignore any .env file."""
    return Settings(_env_file=None, data_dir=tmp_path)


@pytest.fixture
async def sessions(tmp_path: Path):
    """A session factory on a fresh, initialized database."""
    engine = create_engine(f"sqlite+aiosqlite:///{(tmp_path / 'test.db').as_posix()}")
    await init_db(engine)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()

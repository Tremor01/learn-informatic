import os

import pytest
from alembic import command
from alembic.config import Config
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import make_url, text

from app.db import Base
from app.main import create_app
from app.settings import Settings


@pytest.fixture(scope='session')
def postgres_url():
    raw = os.getenv('TEST_DATABASE_URL')
    if not raw:
        return None
    url = make_url(raw)
    if url.drivername != 'postgresql+psycopg' or not (url.database or '').endswith('_test'):
        raise ValueError('TEST_DATABASE_URL must point to a dedicated PostgreSQL database ending in _test')
    with pytest.MonkeyPatch.context() as mp:
        for key, value in {'DATABASE_URL': raw, 'PUBLIC_ORIGIN': 'https://localhost',
                           'APP_SECRET': 'T' * 40, 'TEACHER_PASSWORD_HASH': 'unused'}.items():
            mp.setenv(key, value)
        command.upgrade(Config('alembic.ini'), 'head')
    return raw


@pytest.fixture
def client(tmp_path, postgres_url, request):
    config = Settings(database_url=postgres_url or f'sqlite:///{tmp_path / "classroom.db"}',
                      public_origin='https://localhost', app_secret='T' * 40,
                      teacher_username='test-teacher',
                      teacher_password_hash=PasswordHasher().hash('test-password'),
                      **getattr(request, 'param', {}))
    app = create_app(config, testing=True)
    if postgres_url:
        names = ', '.join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        with app.state.engine.begin() as conn:
            conn.execute(text(f'TRUNCATE {names} RESTART IDENTITY'))
    else:
        Base.metadata.create_all(app.state.engine)
    with TestClient(app, base_url=config.public_origin, headers={'Origin': config.public_origin}) as browser:
        yield browser

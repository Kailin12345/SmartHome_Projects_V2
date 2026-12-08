from collections.abc import Generator

import pytest
from app.core.config import get_settings
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

import app.models  # noqa: F401 -- registers all ORM tables
from app.db.base import Base
from app.db.session import build_engine, get_db
from app.main import app


@pytest.fixture
def test_engine() -> Generator[Engine, None, None]:
    engine = build_engine("sqlite://")
    Base.metadata.create_all(engine)
    yield engine
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def client(test_engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Generator[TestClient, None, None]:
    monkeypatch.setenv("JWT_SECRET_KEY", "test-only-signing-secret-at-least-32-bytes")
    get_settings.cache_clear()
    testing_session = sessionmaker(
        bind=test_engine, autoflush=False, expire_on_commit=False
    )

    def override_get_db() -> Generator[Session, None, None]:
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    get_settings.cache_clear()


@pytest.fixture
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    test_session = sessionmaker(bind=test_engine, autoflush=False, expire_on_commit=False)
    with test_session() as session:
        yield session

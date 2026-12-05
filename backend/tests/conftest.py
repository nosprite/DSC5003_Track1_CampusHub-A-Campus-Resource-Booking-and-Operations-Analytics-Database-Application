import os
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

test_url = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://campushub:campushub-local@localhost:55432/campushub_test",
)
if not test_url.rsplit("/", 1)[-1].endswith("_test"):
    raise RuntimeError("Tests require a dedicated database whose name ends in _test")
os.environ["DATABASE_URL"] = test_url
os.environ["REDIS_URL"] = os.environ.get("TEST_REDIS_URL", "redis://localhost:56379/15")
os.environ["AGENT_MODE"] = "demo"

from app.auth import hash_password, token_for  # noqa: E402
from app.cache import redis_client  # noqa: E402
from app.db import SessionLocal, engine, init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Resource, User, utcnow  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    init_db()
    yield
    engine.dispose()


@pytest.fixture(autouse=True)
def clean_database(database):
    with engine.begin() as connection:
        connection.execute(
            text(
                "TRUNCATE audit_logs, daily_stats, notifications, waitlist, bookings, resources, users "
                "RESTART IDENTITY CASCADE"
            )
        )
    # Database 15 is reserved for this test suite. Never flush a broker/production database.
    if redis_client.connection_pool.connection_kwargs.get("db") != 15:
        raise RuntimeError("Tests require Redis database 15")
    redis_client.flushdb()


@pytest.fixture(scope="session")
def password_hash():
    return hash_password("TestPass123!")


@pytest.fixture
def actors(password_hash):
    with SessionLocal.begin() as db:
        users = [
            User(email=f"{name}@example.edu", name=name, role=role, password_hash=password_hash)
            for name, role in [
                ("alice", "student"),
                ("bob", "student"),
                ("carol", "student"),
                ("admin", "admin"),
            ]
        ]
        db.add_all(users)
        db.flush()
        return {
            user.name: {"id": user.id, "headers": {"Authorization": f"Bearer {token_for(user)}"}}
            for user in users
        }


@pytest.fixture
def client():
    with TestClient(app) as session:
        yield session


@pytest.fixture
def resource(actors):
    with SessionLocal.begin() as db:
        item = Resource(
            owner_id=actors["alice"]["id"],
            name="静思自习室",
            kind="study_room",
            location="图书馆 3F",
            capacity=6,
            description="安静学习空间",
        )
        db.add(item)
        db.flush()
        return item.id


@pytest.fixture
def slot():
    start = (utcnow() + timedelta(days=2)).replace(minute=0, second=0, microsecond=0)
    return {"start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()}


@pytest.fixture
def book(client, actors, resource, slot):
    def create(who="alice", key="test-booking-unique", **updates):
        return client.post(
            "/api/bookings",
            headers=actors[who]["headers"],
            json={"resource_id": resource, **slot, "idempotency_key": key, **updates},
        )

    return create

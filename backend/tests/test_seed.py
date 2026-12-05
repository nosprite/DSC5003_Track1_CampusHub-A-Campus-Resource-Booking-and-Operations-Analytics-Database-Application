"""Seed reproducibility against the dedicated PostgreSQL test database."""

from sqlalchemy import func, select
from app.db import SessionLocal
from app.models import Booking, Resource, User
from app.seed import seed


def test_seed_repeat_is_idempotent_and_has_user_facing_descriptions():
    first = seed(days=2, users=3, resources=3, seed_value=20261114)
    with SessionLocal() as db:
        before = tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (User, Resource, Booking)
        )
        assert before[0] == 4
        assert before[1] == 3
        assert before[2] > 0
        assert first["new_bookings"] == before[2]
        assert all("[seed:" not in text for text in db.scalars(select(Resource.description)))
    second = seed(days=2, users=3, resources=3, seed_value=20261114)
    with SessionLocal() as db:
        after = tuple(
            db.scalar(select(func.count()).select_from(model))
            for model in (User, Resource, Booking)
        )
        assert after == before
        assert second["new_bookings"] == 0
        assert all("[seed:" not in text for text in db.scalars(select(Resource.description)))

from datetime import timedelta
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from redis.exceptions import ConnectionError
from sqlalchemy import select

from app import cache, services
from app.auth import hash_password, user_from_token, verify_password
from app.db import SessionLocal
from app.models import Booking, DailyStat, Notification, Waitlist, utcnow
from app.schemas import ResourceUpdate
from app.tasks import compute_daily_stats, dispatch_notifications, expire_bookings, send_reminders


def test_password_hash_and_token_failure(actors):
    encoded = hash_password("Passw0rd!")
    assert verify_password("Passw0rd!", encoded)
    assert not verify_password("different", encoded)
    assert not verify_password("Passw0rd!", "malformed")
    assert not verify_password("Passw0rd!", encoded.replace("pbkdf2_sha256", "other"))
    with SessionLocal() as db, pytest.raises(HTTPException):
        user_from_token(db, "invalid")


def test_cache_redis_failure_still_loads_and_locks():
    with patch.object(cache.redis_client, "get", side_effect=ConnectionError):
        assert cache.cached_resources({"q": "failure"}, lambda: {"items": [1]}) == {"items": [1]}
    with patch.object(cache.redis_client, "set", side_effect=ConnectionError):
        with cache.resource_lock(2):
            pass
    with patch.object(cache.redis_client, "incr", side_effect=ConnectionError):
        cache.invalidate_resources()
    with patch.object(cache.redis_client, "setex", side_effect=ConnectionError):
        cache.store_booking_state({"id": 2})
        assert cache.cached_resources({"uncached": True}, lambda: {"ok": True})["ok"]
    with patch.object(cache.redis_client, "mget", side_effect=ConnectionError):
        assert not cache.cache_metrics()["available"]
    with patch.object(cache.redis_client, "eval", side_effect=ConnectionError):
        with cache.resource_lock(23):
            pass


def test_redis_outage_does_not_allow_duplicate_booking(book):
    with (
        patch.object(cache.redis_client, "set", side_effect=ConnectionError),
        patch.object(cache.redis_client, "setex", side_effect=ConnectionError),
    ):
        assert book().status_code == 201
        assert book(who="bob", key="offline-conflict").status_code == 409


def test_outbox_retries_are_idempotent(book):
    book()
    assert dispatch_notifications.run()["delivered"] == 1
    assert dispatch_notifications.run()["delivered"] == 0
    with SessionLocal() as db:
        item = db.scalar(select(Notification))
        assert item.delivered_at and item.delivery_attempts == 1


def test_reminders_expiration_and_daily_stats(actors, resource):
    now = utcnow()
    with SessionLocal.begin() as db:
        db.add_all(
            [
                Booking(
                    user_id=actors["alice"]["id"],
                    resource_id=resource,
                    start_at=now + timedelta(minutes=15),
                    end_at=now + timedelta(minutes=45),
                    status="confirmed",
                    idempotency_key="reminder-interval",
                ),
                Booking(
                    user_id=actors["bob"]["id"],
                    resource_id=resource,
                    start_at=now - timedelta(hours=2),
                    end_at=now - timedelta(hours=1),
                    status="confirmed",
                    idempotency_key="expired-interval",
                ),
                Waitlist(
                    user_id=actors["carol"]["id"],
                    resource_id=resource,
                    start_at=now - timedelta(hours=1),
                    end_at=now + timedelta(hours=1),
                ),
            ]
        )
    assert send_reminders.run()["reminders"] == 1
    assert send_reminders.run()["reminders"] == 0
    expired = expire_bookings.run()
    assert expired == {"completed": 1, "expired_waitlist": 1}
    assert expire_bookings.run()["completed"] == 0
    assert compute_daily_stats.run(30)["rows_updated"] > 0
    assert compute_daily_stats.run(30)["rows_updated"] > 0
    with SessionLocal() as db:
        assert db.scalar(select(DailyStat)).booked_minutes >= 0
        assert len(db.scalars(select(Notification)).all()) == 3


def test_admin_services_check_permissions_and_null_fields(actors, resource):
    from app.models import User

    with SessionLocal() as db:
        user = db.get(User, actors["alice"]["id"])
        admin = db.get(User, actors["admin"]["id"])
        with pytest.raises(HTTPException):
            services.update_resource(db, user, resource, ResourceUpdate(version=1, name="x"))
        with pytest.raises(HTTPException):
            services.update_resource(db, admin, resource, ResourceUpdate(version=1, name=None))
        for args in [{"page": 0}, {"kind": "invalid"}]:
            with pytest.raises(HTTPException):
                services.list_resources(db, user, **args)
        with pytest.raises(HTTPException):
            services.analytics(db, user)


def test_health_degraded_and_availability_missing(client, actors, resource, slot):
    with patch.object(cache.redis_client, "ping", side_effect=ConnectionError):
        response = client.get("/api/health")
        assert response.status_code == 200 and response.json()["status"] == "degraded"
    assert (
        client.get(
            "/api/resources/9999/availability", params=slot, headers=actors["alice"]["headers"]
        ).status_code
        == 404
    )
    assert (
        client.get(
            f"/api/resources/{resource}/availability",
            params={"start_at": "2026-01-01T00:00:00", "end_at": "2026-01-01T01:00:00"},
            headers=actors["alice"]["headers"],
        ).status_code
        == 422
    )

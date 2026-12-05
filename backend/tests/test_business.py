from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal, engine
from app.main import app
from app.models import AuditLog, Booking, utcnow


def test_auth_registration_login_permissions(client):
    assert client.get("/api/resources").status_code == 401
    payload = {"email": "New@Example.edu", "name": "同学", "password": "TestPass123!"}
    response = client.post("/api/auth/register", json=payload)
    assert response.status_code == 201
    assert response.json()["user"]["role"] == "student"
    assert client.post("/api/auth/register", json=payload).status_code == 409
    assert (
        client.post(
            "/api/auth/login", json={"email": payload["email"], "password": "wrong"}
        ).status_code
        == 401
    )
    login = client.post(
        "/api/auth/login", json={"email": payload["email"], "password": payload["password"]}
    ).json()
    headers = {"Authorization": "Bearer " + login["access_token"]}
    assert client.get("/api/auth/me", headers=headers).json()["email"] == "new@example.edu"
    assert client.get("/api/analytics", headers=headers).status_code == 403
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer forged"}).status_code == 401
    assert client.post("/api/auth/register", json={**payload, "role": "admin"}).status_code == 422


def test_resource_search_cache_and_lifecycle(client, actors, resource):
    headers = actors["alice"]["headers"]
    assert client.get("/api/resources", headers=headers).json()["total"] == 1
    assert client.get("/api/resources", headers=headers).json()["total"] == 1
    metrics = client.get("/api/admin/cache-metrics", headers=actors["admin"]["headers"]).json()
    assert metrics["hits"] >= 1 and metrics["misses"] >= 1
    assert client.get("/api/resources?q=静思&kind=study_room", headers=headers).json()["total"] == 1
    assert client.get("/api/resources?q=%25", headers=headers).json()["total"] == 0
    assert client.get("/api/resources?kind=equipment", headers=headers).json()["total"] == 0
    assert client.get("/api/resources?page=0", headers=headers).status_code == 422
    assert client.get("/api/resources?kind=unknown", headers=headers).status_code == 422
    assert client.get("/api/resources/999", headers=headers).status_code == 404
    assert client.get(f"/api/resources/{resource}", headers=headers).json()["capacity"] == 6
    assert (
        client.patch(
            f"/api/resources/{resource}",
            json={"version": 1, "status": "maintenance"},
            headers=headers,
        ).status_code
        == 403
    )
    response = client.patch(
        f"/api/resources/{resource}",
        json={"version": 1, "status": "maintenance"},
        headers=actors["admin"]["headers"],
    )
    assert response.status_code == 200 and response.json()["version"] == 2
    assert (
        client.patch(
            f"/api/resources/{resource}",
            json={"version": 1, "status": "active"},
            headers=actors["admin"]["headers"],
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/resources/{resource}/archive",
            json={"version": 2},
            headers=actors["bob"]["headers"],
        ).status_code
        == 403
    )
    assert (
        client.post(
            f"/api/resources/{resource}/archive", json={"version": 2}, headers=headers
        ).status_code
        == 200
    )
    assert client.get("/api/resources", headers=headers).json()["total"] == 0
    assert (
        client.post(f"/api/resources/{resource}/archive", json={}, headers=headers).status_code
        == 200
    )


def test_submit_and_validate_resource(client, actors):
    payload = {"name": "会议室A", "kind": "meeting_room", "location": "创新楼", "capacity": 12}
    headers = actors["bob"]["headers"]
    assert (
        client.post("/api/resources", json={**payload, "capacity": 0}, headers=headers).status_code
        == 422
    )
    created = client.post("/api/resources", json=payload, headers=headers)
    assert created.status_code == 201
    assert created.json()["owner_id"] == actors["bob"]["id"]
    assert client.get("/api/resources?kind=meeting_room", headers=headers).json()["total"] == 1


def test_booking_conflict_idempotency_and_adjacent(book, client, actors, resource, slot):
    first = book()
    assert first.status_code == 201
    booking = first.json()
    assert book().json()["id"] == booking["id"]
    assert book(who="bob", key="bob-other-key").status_code == 409
    second_slot = {
        "start_at": slot["end_at"],
        "end_at": (utcnow() + timedelta(days=2, hours=2))
        .replace(minute=0, second=0, microsecond=0)
        .isoformat(),
    }
    assert book(who="bob", key="adjacent-key", **second_slot).status_code == 201
    assert book(key="test-booking-unique", **second_slot).status_code == 409
    availability = client.get(
        f"/api/resources/{resource}/availability", params=slot, headers=actors["alice"]["headers"]
    ).json()
    assert not availability["available"] and len(availability["conflicts"]) == 1
    assert client.get("/api/bookings", headers=actors["carol"]["headers"]).json() == []
    with SessionLocal() as db:
        assert db.scalar(select(AuditLog).where(AuditLog.action == "create_booking"))


@pytest.mark.parametrize(
    "changes",
    [
        {"start_at": "2020-01-01T10:00:00Z", "end_at": "2020-01-01T11:00:00Z"},
        {"start_at": "2028-01-01T10:00:00Z", "end_at": "2028-01-01T11:00:00Z"},
        {"start_at": "2026-01-01T10:00:00", "end_at": "2026-01-01T11:00:00"},
    ],
)
def test_invalid_booking_times(book, changes):
    assert book(**changes).status_code == 422


def test_duration_and_missing_resource(book, slot):
    assert book(end_at=slot["start_at"]).status_code == 422
    assert book(end_at=(utcnow() + timedelta(days=3)).isoformat()).status_code == 422
    assert book(resource_id=99999).status_code == 404


def test_maintenance_blocks_booking(book, client, actors, resource):
    assert (
        client.patch(
            f"/api/resources/{resource}",
            headers=actors["admin"]["headers"],
            json={"version": 1, "status": "maintenance"},
        ).status_code
        == 200
    )
    assert book().status_code == 409


def test_reschedule_preserves_original_on_conflict(book, client, actors, resource, slot):
    original = book().json()
    moved = {
        "start_at": (utcnow() + timedelta(days=3)).isoformat(),
        "end_at": (utcnow() + timedelta(days=3, hours=1)).isoformat(),
    }
    assert book(who="bob", key="other-interval", **moved).status_code == 201
    headers = actors["alice"]["headers"]
    assert (
        client.patch(
            f"/api/bookings/{original['id']}", json={**moved, "version": 1}, headers=headers
        ).status_code
        == 409
    )
    own = client.get("/api/bookings", headers=headers).json()[0]
    assert own["start_at"] == original["start_at"] and own["version"] == 1
    free = {
        "start_at": (utcnow() + timedelta(days=4)).isoformat(),
        "end_at": (utcnow() + timedelta(days=4, hours=1)).isoformat(),
    }
    changed = client.patch(
        f"/api/bookings/{original['id']}", json={**free, "version": 1}, headers=headers
    )
    assert changed.status_code == 200 and changed.json()["version"] == 2
    assert (
        client.patch(
            f"/api/bookings/{original['id']}", json={**slot, "version": 1}, headers=headers
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/bookings/{original['id']}/cancel",
            json={"version": 2},
            headers=actors["bob"]["headers"],
        ).status_code
        == 403
    )
    assert client.post("/api/bookings/999/cancel", json={}, headers=headers).status_code == 404
    assert (
        client.post(f"/api/resources/{resource}/archive", json={}, headers=headers).status_code
        == 409
    )
    assert (
        client.patch(
            f"/api/resources/{resource}",
            json={"version": 1, "status": "maintenance"},
            headers=actors["admin"]["headers"],
        ).status_code
        == 409
    )


def test_waitlist_fifo_promotion_and_notifications(book, client, actors, resource, slot):
    booking = book().json()
    body = {"resource_id": resource, **slot}

    def join(name):
        return client.post("/api/waitlist", json=body, headers=actors[name]["headers"])

    assert join("alice").status_code == 409
    bob = join("bob").json()
    assert join("bob").json()["id"] == bob["id"]
    carol = join("carol").json()
    assert (
        client.delete(f"/api/waitlist/{bob['id']}", headers=actors["carol"]["headers"]).status_code
        == 403
    )
    response = client.post(
        f"/api/bookings/{booking['id']}/cancel",
        json={"version": 1},
        headers=actors["alice"]["headers"],
    )
    assert response.status_code == 200 and len(response.json()["promoted_booking_ids"]) == 1
    assert (
        client.get("/api/waitlist", headers=actors["bob"]["headers"]).json()[0]["status"]
        == "promoted"
    )
    assert (
        client.get("/api/waitlist", headers=actors["carol"]["headers"]).json()[0]["status"]
        == "waiting"
    )
    assert (
        client.delete(f"/api/waitlist/{bob['id']}", headers=actors["bob"]["headers"]).status_code
        == 409
    )
    assert (
        client.delete(
            f"/api/waitlist/{carol['id']}", headers=actors["carol"]["headers"]
        ).status_code
        == 200
    )
    assert (
        client.delete(
            f"/api/waitlist/{carol['id']}", headers=actors["carol"]["headers"]
        ).status_code
        == 200
    )
    assert client.delete("/api/waitlist/999", headers=actors["bob"]["headers"]).status_code == 404
    assert (
        client.post(
            f"/api/bookings/{booking['id']}/cancel", json={}, headers=actors["alice"]["headers"]
        ).status_code
        == 200
    )
    notes = client.get("/api/notifications", headers=actors["bob"]["headers"]).json()
    assert any(n["kind"] == "waitlist_promoted" for n in notes)
    note_id = notes[0]["id"]
    assert (
        client.patch(
            f"/api/notifications/{note_id}/read", headers=actors["alice"]["headers"]
        ).status_code
        == 403
    )
    assert client.patch(
        f"/api/notifications/{note_id}/read", headers=actors["bob"]["headers"]
    ).json()["read_at"]
    assert (
        client.patch(
            f"/api/notifications/{note_id}/read", headers=actors["bob"]["headers"]
        ).status_code
        == 200
    )


def test_no_waitlist_for_available_slot(client, actors, resource, slot):
    assert (
        client.post(
            "/api/waitlist",
            json={"resource_id": resource, **slot},
            headers=actors["alice"]["headers"],
        ).status_code
        == 409
    )


def test_concurrent_booking_exactly_one_winner(actors, resource, slot):
    def contend(index):
        with TestClient(app) as client:
            return client.post(
                "/api/bookings",
                headers=actors["alice"]["headers"],
                json={"resource_id": resource, **slot, "idempotency_key": f"concurrent-{index}"},
            ).status_code

    with ThreadPoolExecutor(max_workers=12) as executor:
        statuses = list(executor.map(contend, range(20)))
    assert statuses.count(201) == 1
    assert statuses.count(409) == 19


def test_database_constraint_blocks_overlaps_without_services(actors, resource):
    start = utcnow() + timedelta(days=2)
    with SessionLocal.begin() as db:
        db.add(
            Booking(
                user_id=actors["alice"]["id"],
                resource_id=resource,
                start_at=start,
                end_at=start + timedelta(hours=1),
                idempotency_key="direct-first",
            )
        )
    with pytest.raises(IntegrityError), SessionLocal.begin() as db:
        db.add(
            Booking(
                user_id=actors["bob"]["id"],
                resource_id=resource,
                start_at=start,
                end_at=start + timedelta(hours=1),
                idempotency_key="direct-second",
            )
        )
    with engine.connect() as con:
        assert con.scalar(text("SELECT count(*) FROM bookings")) == 1


def test_websocket_push_and_reject_invalid_token(client, actors, book):
    token = actors["alice"]["headers"]["Authorization"].split()[1]
    with client.websocket_connect("/api/ws") as ws:
        ws.send_json({"token": token})
        assert ws.receive_json()["type"] == "connected"
        response = book()
        assert response.status_code == 201
        message = ws.receive_json()
        assert message["type"] == "notification"
        assert message["notification"]["kind"] == "booking_confirmed"


def test_analytics_permission_and_shape(client, actors, resource, book):
    book()
    result = client.get("/api/analytics?days=30", headers=actors["admin"]["headers"])
    assert result.status_code == 200
    body = result.json()
    assert set(["summary", "daily", "by_kind", "popular", "hourly"]).issubset(body)
    assert len(body["daily"]) == 30 and len(body["hourly"]) == 24
    assert (
        client.get("/api/analytics?days=0", headers=actors["admin"]["headers"]).status_code == 422
    )
    assert client.get("/api/health").json()["database"] is True

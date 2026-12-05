"""Regression coverage for live order counters and cross-user analytics refresh."""

from datetime import timedelta
from unittest.mock import patch

from redis.exceptions import ConnectionError

from app import services
from app.db import SessionLocal
from app.main import websocket_analytics_revision
from app.models import Booking, User, utcnow


def dashboard(client, actors, days=30):
    response = client.get(f"/api/analytics?days={days}", headers=actors["admin"]["headers"])
    assert response.status_code == 200
    return response.json()


def revision():
    with SessionLocal() as db:
        return services.analytics_revision(db)


def test_future_booking_and_cancellation_immediately_change_order_counters(client, actors, book):
    assert dashboard(client, actors)["summary"]["total_bookings"] == 0
    booking = book().json()
    body = dashboard(client, actors)
    assert body["summary"]["total_bookings"] == 1
    assert body["summary"]["confirmed_bookings"] == 1
    assert body["summary"]["cancelled_bookings"] == 0
    assert body["summary"]["booked_hours"] == 1
    assert body["summary"]["utilization_rate"] == 0
    assert sum(day["bookings"] for day in body["daily"]) == 0
    assert "created_at" in body["period"]["summary_cohort"]
    assert "start_at" in body["period"]["chart_cohort"]

    cancelled = client.post(
        f"/api/bookings/{booking['id']}/cancel",
        headers=actors["alice"]["headers"],
        json={"version": booking["version"]},
    )
    assert cancelled.status_code == 200
    summary = dashboard(client, actors)["summary"]
    assert summary["total_bookings"] == 1
    assert summary["confirmed_bookings"] == 0
    assert summary["cancelled_bookings"] == 1
    assert summary["cancellation_rate"] == 1
    assert summary["booked_hours"] == 0


def test_history_and_creation_cohorts_are_explicitly_separate(client, actors, resource, book):
    start = utcnow() - timedelta(days=2)
    with SessionLocal.begin() as db:
        db.add(
            Booking(
                user_id=actors["alice"]["id"],
                resource_id=resource,
                start_at=start,
                end_at=start + timedelta(hours=2),
                created_at=start - timedelta(days=40),
                status="completed",
                idempotency_key="historical-order-outside-creation-period",
            )
        )
    assert book().status_code == 201
    body = dashboard(client, actors, days=7)
    assert body["summary"]["total_bookings"] == 1
    assert body["summary"]["booked_hours"] == 1
    assert body["summary"]["utilization_rate"] == round(2 / (7 * 24), 4)
    assert sum(day["bookings"] for day in body["daily"]) == 1
    assert sum(day["hours"] for day in body["daily"]) == 2
    assert body["by_kind"][0]["bookings"] == 1
    assert body["popular"][0]["hours"] == 2


def test_waitlist_promotion_and_reschedule_change_revision(client, actors, resource, slot, book):
    initial = revision()
    booking = book().json()
    after_booking = revision()
    assert initial != after_booking
    assert book().status_code == 201
    assert revision() == after_booking  # Idempotent retries do not manufacture refreshes.
    joined = client.post(
        "/api/waitlist",
        headers=actors["bob"]["headers"],
        json={"resource_id": resource, **slot},
    )
    assert joined.status_code == 201
    cancelled = client.post(
        f"/api/bookings/{booking['id']}/cancel",
        headers=actors["alice"]["headers"],
        json={"version": booking["version"]},
    )
    assert cancelled.status_code == 200
    promoted = client.get("/api/bookings", headers=actors["bob"]["headers"]).json()[0]
    before_move = revision()
    assert before_move != after_booking
    assert promoted["id"] in cancelled.json()["promoted_booking_ids"]
    summary = dashboard(client, actors)["summary"]
    assert summary["total_bookings"] == 2
    assert summary["confirmed_bookings"] == 1
    assert summary["cancelled_bookings"] == 1
    assert summary["booked_hours"] == 1
    start = utcnow() + timedelta(days=3)
    moved = client.patch(
        f"/api/bookings/{promoted['id']}",
        headers=actors["bob"]["headers"],
        json={
            "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=2)).isoformat(),
            "version": promoted["version"],
        },
    )
    assert moved.status_code == 200
    assert revision() != before_move
    assert dashboard(client, actors)["summary"]["booked_hours"] == 2


def test_admin_socket_sees_student_changes_without_redis(client, actors, book):
    token = actors["admin"]["headers"]["Authorization"].split()[1]
    with patch("app.main.AsyncRedis.from_url", side_effect=ConnectionError("offline")):
        with client.websocket_connect("/api/ws") as socket:
            socket.send_json({"token": token})
            assert socket.receive_json()["type"] == "connected"
            booking = book().json()
            assert socket.receive_json() == {"type": "analytics_changed"}
            assert client.get("/api/notifications", headers=actors["admin"]["headers"]).json() == []
            response = client.post(
                f"/api/bookings/{booking['id']}/cancel",
                headers=actors["alice"]["headers"],
                json={"version": booking["version"]},
            )
            assert response.status_code == 200
            assert socket.receive_json() == {"type": "analytics_changed"}


def test_analytics_hint_is_restricted_to_current_administrators(actors):
    assert websocket_analytics_revision(actors["alice"]["id"]) is None
    assert websocket_analytics_revision(99999) is None
    assert websocket_analytics_revision(actors["admin"]["id"]) is not None
    with SessionLocal.begin() as db:
        db.get(User, actors["admin"]["id"]).role = "student"
    assert websocket_analytics_revision(actors["admin"]["id"]) is None

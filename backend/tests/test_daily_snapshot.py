"""Daily projections discard cohorts that no longer have source bookings."""

from datetime import timedelta
from sqlalchemy import select
from app.db import SessionLocal
from app.models import Booking, DailyStat, utcnow
from app.tasks import compute_daily_stats


def test_daily_snapshot_rebuild_removes_old_date_after_booking_moves(resource, actors):
    now = utcnow().replace(hour=10, minute=0, second=0, microsecond=0)
    old_start = now - timedelta(days=2)
    new_start = now - timedelta(days=1)
    with SessionLocal.begin() as db:
        booking = Booking(
            user_id=actors["alice"]["id"],
            resource_id=resource,
            start_at=old_start,
            end_at=old_start + timedelta(hours=1),
            status="completed",
            idempotency_key="daily-snapshot-move",
        )
        db.add(booking)
        db.flush()
        booking_id = booking.id
    compute_daily_stats.run(days=4)
    with SessionLocal() as db:
        old = db.scalar(
            select(DailyStat).where(
                DailyStat.resource_id == resource, DailyStat.day == old_start.date()
            )
        )
        assert old.bookings_count == 1
        assert old.booked_minutes == 60
    with SessionLocal.begin() as db:
        booking = db.get(Booking, booking_id)
        booking.start_at = new_start
        booking.end_at = new_start + timedelta(hours=2)
    compute_daily_stats.run(days=4)
    with SessionLocal() as db:
        old = db.scalar(
            select(DailyStat).where(
                DailyStat.resource_id == resource, DailyStat.day == old_start.date()
            )
        )
        assert old is None or (old.bookings_count == 0 and old.booked_minutes == 0)
        new = db.scalar(
            select(DailyStat).where(
                DailyStat.resource_id == resource, DailyStat.day == new_start.date()
            )
        )
        assert new.bookings_count == 1
        assert new.booked_minutes == 120
        assert new.cancelled_count == 0

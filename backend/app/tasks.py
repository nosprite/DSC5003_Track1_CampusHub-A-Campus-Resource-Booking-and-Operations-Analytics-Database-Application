"""Retryable notification outbox, booking maintenance and daily analytics jobs."""

import json
from datetime import timedelta
from celery import Celery
from celery.schedules import crontab
from redis.exceptions import RedisError
from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import OperationalError
from .cache import redis_client
from .config import settings
from .db import SessionLocal
from .models import Booking, DailyStat, Notification, Resource, Waitlist, utcnow
from .services import notification_dict, notify

celery_app = Celery("campushub", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    task_reject_on_worker_lost=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    broker_connection_retry_on_startup=True,
    task_soft_time_limit=120,
    task_time_limit=150,
    beat_schedule={
        "dispatch-notification-outbox": {
            "task": "campushub.dispatch_notifications",
            "schedule": 2.0,
        },
        "finish-bookings": {"task": "campushub.expire_bookings", "schedule": 30.0},
        "booking-reminders": {"task": "campushub.send_reminders", "schedule": 60.0},
        "daily-statistics": {
            "task": "campushub.compute_daily_stats",
            "schedule": crontab(hour=0, minute=10),
        },
    },
)


@celery_app.task(
    name="campushub.dispatch_notifications",
    autoretry_for=(RedisError, OperationalError),
    retry_backoff=True,
    max_retries=5,
)
def dispatch_notifications(limit: int = 100) -> dict:
    """At-least-once publish. Client deduplicates by durable notification ID."""
    with SessionLocal.begin() as db:
        items = db.scalars(
            select(Notification)
            .where(Notification.delivered_at.is_(None))
            .order_by(Notification.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for item in items:
            item.delivery_attempts += 1
            redis_client.publish(
                f"campushub:notifications:{item.user_id}", json.dumps(notification_dict(item))
            )
            item.delivered_at = utcnow()
    return {"delivered": len(items)}


@celery_app.task(
    name="campushub.expire_bookings",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=5,
)
def expire_bookings() -> dict:
    now = utcnow()
    completed = expired = 0
    with SessionLocal() as db:
        resource_ids = db.scalars(
            select(Resource.id).where(
                Resource.id.in_(
                    select(Booking.resource_id).where(
                        Booking.status == "confirmed", Booking.end_at <= now
                    )
                )
                | Resource.id.in_(
                    select(Waitlist.resource_id).where(
                        Waitlist.status == "waiting", Waitlist.start_at <= now
                    )
                )
            )
        ).all()
    for resource_id in resource_ids:
        with SessionLocal.begin() as db:
            resource = db.scalar(
                select(Resource).where(Resource.id == resource_id).with_for_update()
            )
            items = db.scalars(
                select(Booking)
                .where(
                    Booking.resource_id == resource.id,
                    Booking.status == "confirmed",
                    Booking.end_at <= now,
                )
                .with_for_update()
            ).all()
            for item in items:
                item.status = "completed"
                item.version += 1
                completed += 1
                notify(
                    db,
                    item.user_id,
                    "booking_completed",
                    f"{resource.name} 的预约已结束",
                    {"booking_id": item.id},
                    f"booking:{item.id}:completed",
                )
            entries = db.scalars(
                select(Waitlist)
                .where(
                    Waitlist.resource_id == resource.id,
                    Waitlist.status == "waiting",
                    Waitlist.start_at <= now,
                )
                .with_for_update()
            ).all()
            for entry in entries:
                entry.status = "expired"
                expired += 1
                notify(
                    db,
                    entry.user_id,
                    "waitlist_expired",
                    f"{resource.name} 的候补时间已过期",
                    {"waitlist_id": entry.id},
                    f"waitlist:{entry.id}:expired",
                )
    return {"completed": completed, "expired_waitlist": expired}


@celery_app.task(
    name="campushub.send_reminders",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=5,
)
def send_reminders() -> dict:
    now = utcnow()
    with SessionLocal.begin() as db:
        items = db.scalars(
            select(Booking)
            .where(
                Booking.status == "confirmed",
                Booking.reminder_sent.is_(False),
                Booking.start_at > now,
                Booking.start_at <= now + timedelta(minutes=30),
            )
            .order_by(Booking.id)
            .with_for_update(skip_locked=True)
        ).all()
        for item in items:
            resource = db.get(Resource, item.resource_id)
            notify(
                db,
                item.user_id,
                "booking_reminder",
                f"提醒：{resource.name} 的预约将在30分钟内开始",
                {"booking_id": item.id, "start_at": item.start_at.isoformat()},
                f"booking:{item.id}:reminder:{item.version}",
            )
            item.reminder_sent = True
    return {"reminders": len(items)}


@celery_app.task(
    name="campushub.compute_daily_stats",
    autoretry_for=(OperationalError,),
    retry_backoff=True,
    max_retries=5,
)
def compute_daily_stats(days: int = 90) -> dict:
    """Store UTC start-date cohorts, matching the historical usage charts."""
    days = max(1, min(days, 365))
    now = utcnow()
    today = now.date()
    begin = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=days - 1)
    finish = begin + timedelta(days=days)
    day_expr = func.date(Booking.start_at.op("AT TIME ZONE")("UTC"))
    duration = func.extract("epoch", Booking.end_at - Booking.start_at) / 60
    with SessionLocal.begin() as db:
        # Serialize overlapping rebuilds, then replace the complete projection in one transaction.
        # Removing the old range also clears dates whose last booking moved to another date.
        db.execute(text("SELECT pg_advisory_xact_lock(72641831)"))
        db.execute(
            delete(DailyStat).where(
                DailyStat.day >= begin.date(),
                DailyStat.day < finish.date(),
            )
        )
        rows = db.execute(
            select(
                Booking.resource_id,
                day_expr,
                func.count().filter(Booking.status != "cancelled"),
                func.count().filter(Booking.status == "cancelled"),
                func.coalesce(func.sum(duration).filter(Booking.status != "cancelled"), 0),
            )
            .where(Booking.start_at >= begin, Booking.start_at < finish)
            .group_by(Booking.resource_id, day_expr)
        ).all()
        for resource_id, day, count, cancelled, minutes in rows:
            statement = insert(DailyStat).values(
                resource_id=resource_id,
                day=day,
                bookings_count=count,
                cancelled_count=cancelled,
                booked_minutes=float(minutes),
                updated_at=utcnow(),
            )
            db.execute(
                statement.on_conflict_do_update(
                    index_elements=[DailyStat.resource_id, DailyStat.day],
                    set_={
                        "bookings_count": count,
                        "cancelled_count": cancelled,
                        "booked_minutes": float(minutes),
                        "updated_at": utcnow(),
                    },
                )
            )
    return {"rows_updated": len(rows), "through": today.isoformat(), "days": days}

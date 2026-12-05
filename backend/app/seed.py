"""Deterministic, non-uniform, non-overlapping campus fixture generator."""

import argparse
import random
from datetime import timedelta
from sqlalchemy import select
from .auth import hash_password
from .cache import invalidate_resources
from .config import settings
from .db import SessionLocal, init_db
from .models import Booking, Resource, User, utcnow


def resource_description(kind: str) -> str:
    return {
        "study_room": "安静舒适的学习空间，配有独立电源与阅读灯，适合个人专注学习和小组自习。",
        "meeting_room": "灵活开放的协作空间，配备讨论白板与投屏设备，适合课程研讨和社团会议。",
        "equipment": "便携式高清投影设备，适合课程展示与社团活动；请按时归还并保持配件完整。",
    }[kind]


def seed(days: int = 60, users: int = 150, resources: int = 48, seed_value: int = 20261114) -> dict:
    rng = random.Random(seed_value)
    init_db()
    with SessionLocal.begin() as db:
        admin = db.scalar(select(User).where(User.email == "admin@campus.edu"))
        if admin is None:
            admin = User(
                email="admin@campus.edu",
                name="校园运营管理员",
                role="admin",
                password_hash=hash_password("Admin123!"),
            )
            db.add(admin)
            db.flush()
        student = db.scalar(select(User).where(User.email == "student@campus.edu"))
        if student is None:
            student = User(
                email="student@campus.edu",
                name="林同学",
                role="student",
                password_hash=hash_password("Student123!"),
            )
            db.add(student)
            db.flush()
        student_ids = [student.id]
        shared_hash = hash_password("Student123!")
        for index in range(1, users):
            email = f"student{index:03d}@campus.edu"
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(
                    email=email, name=f"同学{index:03d}", role="student", password_hash=shared_hash
                )
                db.add(user)
                db.flush()
            student_ids.append(user.id)
        resource_items = []
        for index in range(resources):
            kind = ["study_room", "meeting_room", "equipment"][index % 3]
            label = {
                "study_room": "静思自习室",
                "meeting_room": "协作会议室",
                "equipment": "共享投影仪",
            }[kind]
            # Draw for every index, even on a repeat run, so fixture sampling stays stable.
            capacity = {
                "study_room": rng.choice([4, 6, 8, 12]),
                "meeting_room": rng.choice([6, 12, 20]),
                "equipment": 1,
            }[kind]
            name = f"{label} {index + 1:02d}"
            resource = db.scalar(
                select(Resource)
                .where(
                    Resource.owner_id == admin.id,
                    Resource.name == name,
                    Resource.kind == kind,
                )
                .order_by(Resource.id)
            )
            if resource is None:
                # Read old fixture markers only for backwards compatibility; never expose new ones.
                marker = f"[seed:{index:03d}]"
                resource = db.scalar(
                    select(Resource)
                    .where(
                        Resource.owner_id == admin.id,
                        Resource.description.contains(marker),
                    )
                    .order_by(Resource.id)
                )
            if resource is None:
                resource = Resource(
                    owner_id=admin.id,
                    name=name,
                    kind=kind,
                    location=f"{['图书馆', '创新中心', '教学楼'][index % 3]} · {(index // 3) % 5 + 1}层",
                    capacity=capacity,
                    description=resource_description(kind),
                    status="maintenance" if index % 23 == 22 else "active",
                )
                db.add(resource)
                db.flush()
            elif "[seed:" in resource.description:
                resource.description = resource_description(kind)
                resource.version += 1
            resource_items.append(resource)
        created = 0
        today = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        existing_keys = set(
            db.scalars(
                select(Booking.idempotency_key).where(Booking.idempotency_key.like("seed:%"))
            ).all()
        )
        for day_index in range(1, days + 1):
            day = today - timedelta(days=day_index)
            weekday_factor = 1 if day.weekday() < 5 else 0.55
            exam_factor = 1.25 if day_index < 20 else 0.8
            for rank, resource in enumerate(resource_items):
                popularity = 0.8 if rank < resources // 3 else 0.48
                for hour in [1, 3, 5, 7, 9, 11]:
                    if rng.random() > min(popularity * weekday_factor * exam_factor, 0.95):
                        continue
                    key = f"seed:{resource.id}:{day.date()}:{hour}"
                    start = day + timedelta(hours=hour)
                    end = start + timedelta(hours=rng.choice([1, 1.5, 2]))
                    cancelled = rng.random() < 0.13
                    user_id = rng.choice(student_ids)
                    if key in existing_keys:
                        continue
                    db.add(
                        Booking(
                            user_id=user_id,
                            resource_id=resource.id,
                            start_at=start,
                            end_at=end,
                            status="cancelled" if cancelled else "completed",
                            idempotency_key=key,
                        )
                    )
                    created += 1
        for offset in [1, 2]:
            for resource in resource_items[:9]:
                if resource.status != "active":
                    continue
                start = today + timedelta(days=offset, hours=2)
                key = f"seed:{resource.id}:{start.date()}:future"
                if key not in existing_keys:
                    db.add(
                        Booking(
                            user_id=student_ids[(resource.id + offset) % len(student_ids)],
                            resource_id=resource.id,
                            start_at=start,
                            end_at=start + timedelta(hours=2),
                            status="confirmed",
                            idempotency_key=key,
                        )
                    )
                    created += 1
    invalidate_resources()
    from .tasks import compute_daily_stats

    compute_daily_stats.run(days=min(days, 365))
    return {
        "users": users + 1,
        "resources": resources,
        "new_bookings": created,
        "history_days": days,
        "seed": seed_value,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=settings.seed_days)
    parser.add_argument("--users", type=int, default=150)
    parser.add_argument("--resources", type=int, default=48)
    parser.add_argument("--seed", type=int, default=20261114)
    args = parser.parse_args()
    if not (1 <= args.days <= 365 and 2 <= args.users <= 10000 and 3 <= args.resources <= 1000):
        parser.error("days 1..365, users 2..10000, resources 3..1000")
    print(seed(args.days, args.users, args.resources, args.seed))

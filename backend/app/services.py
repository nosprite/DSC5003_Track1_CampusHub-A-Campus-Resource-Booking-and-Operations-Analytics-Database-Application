"""Shared transactional business logic for REST and Agent tools."""

from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .cache import cached_resources, invalidate_resources, resource_lock, store_booking_state
from .models import AuditLog, Booking, Notification, Resource, User, Waitlist, utcnow
from .schemas import BookingCreate, BookingUpdate, ResourceCreate, ResourceUpdate, WaitlistCreate


def iso(value: datetime | None) -> str | None:
    return value.astimezone(timezone.utc).isoformat() if value else None


def resource_dict(item: Resource) -> dict:
    return {
        key: getattr(item, key)
        for key in (
            "id",
            "owner_id",
            "name",
            "kind",
            "location",
            "capacity",
            "description",
            "status",
            "version",
        )
    } | {"created_at": iso(item.created_at)}


def booking_dict(item: Booking, resource: Resource | None = None) -> dict:
    result = {
        key: getattr(item, key)
        for key in ("id", "user_id", "resource_id", "status", "version", "idempotency_key")
    }
    result.update(
        {
            "start_at": iso(item.start_at),
            "end_at": iso(item.end_at),
            "created_at": iso(item.created_at),
        }
    )
    if resource:
        result.update(
            {"resource_name": resource.name, "kind": resource.kind, "location": resource.location}
        )
    return result


def waitlist_dict(item: Waitlist, resource: Resource | None = None) -> dict:
    result = {
        key: getattr(item, key) for key in ("id", "user_id", "resource_id", "status", "booking_id")
    }
    result.update(
        {
            "start_at": iso(item.start_at),
            "end_at": iso(item.end_at),
            "created_at": iso(item.created_at),
        }
    )
    if resource:
        result.update({"resource_name": resource.name, "kind": resource.kind})
    return result


def notification_dict(item: Notification) -> dict:
    return {
        "id": item.id,
        "kind": item.kind,
        "message": item.message,
        "payload": item.payload,
        "read_at": iso(item.read_at),
        "created_at": iso(item.created_at),
    }


def audit(
    db: Session,
    user: User,
    action: str,
    entity_type: str,
    entity_id: int,
    before: dict | None,
    after: dict | None,
) -> None:
    db.add(
        AuditLog(
            user_id=user.id,
            source="api",
            action=action,
            status="succeeded",
            entity_type=entity_type,
            entity_id=entity_id,
            before_data=before,
            after_data=after,
            input_data={},
            version=after.get("version") if after else None,
        )
    )


def notify(
    db: Session, user_id: int, kind: str, message: str, payload: dict, event_key: str | None = None
) -> None:
    db.add(
        Notification(
            user_id=user_id,
            kind=kind,
            message=message,
            payload=payload,
            event_key=event_key or str(uuid4()),
        )
    )


@contextmanager
def mutation(db: Session):
    try:
        yield
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        code = getattr(exc.orig, "sqlstate", None)
        if code == "23P01":
            raise HTTPException(status_code=409, detail="该资源的时间段已被预约") from None
        raise HTTPException(status_code=409, detail="操作与现有记录冲突，请刷新后重试") from None
    except Exception:
        db.rollback()
        raise


def validate_slot(start_at: datetime, end_at: datetime, future: bool = True) -> None:
    if start_at.tzinfo is None or end_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="时间必须包含时区")
    if end_at <= start_at:
        raise HTTPException(status_code=422, detail="结束时间必须晚于开始时间")
    if end_at - start_at > timedelta(hours=8):
        raise HTTPException(status_code=422, detail="单次预约最长8小时")
    if future and start_at <= utcnow():
        raise HTTPException(status_code=422, detail="预约开始时间必须在未来")
    if start_at > utcnow() + timedelta(days=90):
        raise HTTPException(status_code=422, detail="最多提前90天预约")


def lock_resource(db: Session, resource_id: int) -> Resource:
    resource = db.scalar(
        select(Resource)
        .where(Resource.id == resource_id)
        .execution_options(populate_existing=True)
        .with_for_update()
    )
    if resource is None:
        raise HTTPException(status_code=404, detail="资源不存在")
    return resource


def active_resource(resource: Resource) -> None:
    if resource.status != "active":
        raise HTTPException(status_code=409, detail="资源当前不可预约")


def conflict(
    db: Session, resource_id: int, start_at: datetime, end_at: datetime, exclude: int | None = None
) -> bool:
    statement = select(Booking.id).where(
        Booking.resource_id == resource_id,
        Booking.status == "confirmed",
        Booking.start_at < end_at,
        Booking.end_at > start_at,
    )
    if exclude is not None:
        statement = statement.where(Booking.id != exclude)
    return db.scalar(statement.limit(1)) is not None


def check_version(actual: int, expected: int | None) -> None:
    if expected is not None and actual != expected:
        raise HTTPException(status_code=409, detail="记录已被更新，请刷新后重试")


def owned_booking(db: Session, user: User, booking_id: int, locked: bool = True) -> Booking:
    statement = select(Booking).where(Booking.id == booking_id)
    if locked:
        statement = statement.execution_options(populate_existing=True).with_for_update()
    item = db.scalar(statement)
    if item is None:
        raise HTTPException(status_code=404, detail="预约不存在")
    if item.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=403, detail="不能操作其他用户的预约")
    return item


def list_resources(
    db: Session,
    user: User | None = None,
    q: str = "",
    kind: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    if page < 1 or page_size < 1 or page_size > 100:
        raise HTTPException(status_code=422, detail="分页参数无效")
    if kind and kind not in ("study_room", "meeting_room", "equipment"):
        raise HTTPException(status_code=422, detail="资源类型无效")
    q = q.strip()[:200]

    def load():
        filters = [Resource.status != "archived"]
        if kind:
            filters.append(Resource.kind == kind)
        if q:
            escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            filters.append(
                (Resource.name + " " + Resource.location + " " + Resource.description).ilike(
                    f"%{escaped}%", escape="\\"
                )
            )
        total = db.scalar(select(func.count()).select_from(Resource).where(*filters))
        items = db.scalars(
            select(Resource)
            .where(*filters)
            .order_by(Resource.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        return {
            "items": [resource_dict(item) for item in items],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    return cached_resources({"q": q, "kind": kind, "page": page, "page_size": page_size}, load)


def create_resource(db: Session, user: User, data: ResourceCreate) -> dict:
    with mutation(db):
        resource = Resource(**data.model_dump(), owner_id=user.id, status="active")
        db.add(resource)
        db.flush()
        result = resource_dict(resource)
        audit(db, user, "create_resource", "resource", resource.id, None, result)
    invalidate_resources()
    return result


def close_resource_waitlist(db: Session, resource: Resource) -> None:
    entries = db.scalars(
        select(Waitlist)
        .where(Waitlist.resource_id == resource.id, Waitlist.status == "waiting")
        .with_for_update()
    ).all()
    for entry in entries:
        entry.status = "expired"
        notify(
            db,
            entry.user_id,
            "resource_unavailable",
            f"{resource.name} 已暂停开放，候补已结束",
            {"waitlist_id": entry.id, "resource_id": resource.id},
            f"waitlist:{entry.id}:resource_closed",
        )


def update_resource(db: Session, user: User, resource_id: int, data: ResourceUpdate) -> dict:
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="资源修改需要管理员权限")
    with resource_lock(resource_id), mutation(db):
        resource = lock_resource(db, resource_id)
        check_version(resource.version, data.version)
        before = resource_dict(resource)
        updates = data.model_dump(exclude_unset=True, exclude={"version"})
        if any(value is None for value in updates.values()):
            raise HTTPException(status_code=422, detail="资源字段不能设为 null")
        if updates.get("status") in ("maintenance", "archived"):
            pending = db.scalar(
                select(Booking.id)
                .where(
                    Booking.resource_id == resource_id,
                    Booking.status == "confirmed",
                    Booking.end_at > utcnow(),
                )
                .limit(1)
            )
            if pending is not None:
                raise HTTPException(status_code=409, detail="资源仍有未结束预约，暂不能停用")
        for key, value in updates.items():
            setattr(resource, key, value)
        resource.version += 1
        if resource.status != "active":
            close_resource_waitlist(db, resource)
        db.flush()
        result = resource_dict(resource)
        audit(db, user, "update_resource", "resource", resource.id, before, result)
    invalidate_resources()
    return result


def archive_resource(db: Session, user: User, resource_id: int, version: int | None = None) -> dict:
    with resource_lock(resource_id), mutation(db):
        resource = lock_resource(db, resource_id)
        if user.role != "admin" and resource.owner_id != user.id:
            raise HTTPException(status_code=403, detail="仅资源提交者或管理员可以归档")
        if resource.status == "archived":
            return resource_dict(resource)
        check_version(resource.version, version)
        if (
            db.scalar(
                select(Booking.id)
                .where(
                    Booking.resource_id == resource_id,
                    Booking.status == "confirmed",
                    Booking.end_at > utcnow(),
                )
                .limit(1)
            )
            is not None
        ):
            raise HTTPException(status_code=409, detail="资源仍有未结束预约，暂不能归档")
        before = resource_dict(resource)
        resource.status = "archived"
        resource.version += 1
        close_resource_waitlist(db, resource)
        db.flush()
        result = resource_dict(resource)
        audit(db, user, "archive_resource", "resource", resource.id, before, result)
    invalidate_resources()
    return result


def availability(db: Session, resource_id: int, start_at: datetime, end_at: datetime) -> dict:
    validate_slot(start_at, end_at, future=False)
    resource = db.get(Resource, resource_id)
    if resource is None:
        raise HTTPException(status_code=404, detail="资源不存在")
    slots = db.scalars(
        select(Booking)
        .where(
            Booking.resource_id == resource_id,
            Booking.status == "confirmed",
            Booking.start_at < end_at,
            Booking.end_at > start_at,
        )
        .order_by(Booking.start_at)
    ).all()
    return {
        "resource_id": resource_id,
        "available": resource.status == "active" and not slots,
        "status": resource.status,
        "conflicts": [
            {"start_at": iso(item.start_at), "end_at": iso(item.end_at)} for item in slots
        ],
    }


def list_bookings(db: Session, user: User) -> list[dict]:
    rows = db.execute(
        select(Booking, Resource)
        .join(Resource, Resource.id == Booking.resource_id)
        .where(Booking.user_id == user.id)
        .order_by(Booking.start_at.desc())
        .limit(500)
    ).all()
    return [booking_dict(item, resource) for item, resource in rows]


def same_booking_input(item: Booking, data: BookingCreate) -> bool:
    return (
        item.resource_id == data.resource_id
        and item.start_at == data.start_at
        and item.end_at == data.end_at
    )


def create_booking(db: Session, user: User, data: BookingCreate) -> dict:
    existing = db.scalar(
        select(Booking).where(
            Booking.user_id == user.id, Booking.idempotency_key == data.idempotency_key
        )
    )
    if existing:
        if not same_booking_input(existing, data):
            raise HTTPException(status_code=409, detail="相同幂等键不能用于不同预约参数")
        return booking_dict(existing, db.get(Resource, existing.resource_id))
    validate_slot(data.start_at, data.end_at)
    with resource_lock(data.resource_id), mutation(db):
        resource = lock_resource(db, data.resource_id)
        active_resource(resource)
        existing = db.scalar(
            select(Booking).where(
                Booking.user_id == user.id, Booking.idempotency_key == data.idempotency_key
            )
        )
        if existing:
            if not same_booking_input(existing, data):
                raise HTTPException(status_code=409, detail="相同幂等键不能用于不同预约参数")
            return booking_dict(existing, resource)
        if conflict(db, resource.id, data.start_at, data.end_at):
            raise HTTPException(status_code=409, detail="该时段已被预约，可以加入候补")
        booking = Booking(**data.model_dump(), user_id=user.id)
        db.add(booking)
        db.flush()
        result = booking_dict(booking, resource)
        notify(
            db,
            user.id,
            "booking_confirmed",
            f"已预约 {resource.name}",
            {"booking_id": booking.id},
            f"booking:{booking.id}:confirmed",
        )
        audit(db, user, "create_booking", "booking", booking.id, None, result)
    store_booking_state(result)
    return result


def promote_waitlist(db: Session, resource: Resource) -> list[int]:
    promoted = []
    now = utcnow()
    entries = db.scalars(
        select(Waitlist)
        .where(Waitlist.resource_id == resource.id, Waitlist.status == "waiting")
        .order_by(Waitlist.created_at, Waitlist.id)
        .with_for_update()
    ).all()
    for item in entries:
        if item.start_at <= now:
            item.status = "expired"
            continue
        if resource.status != "active" or conflict(db, resource.id, item.start_at, item.end_at):
            continue
        booking = Booking(
            user_id=item.user_id,
            resource_id=resource.id,
            start_at=item.start_at,
            end_at=item.end_at,
            idempotency_key=f"waitlist:{item.id}",
        )
        db.add(booking)
        db.flush()
        item.status = "promoted"
        item.booking_id = booking.id
        promoted.append(booking.id)
        notify(
            db,
            item.user_id,
            "waitlist_promoted",
            f"候补成功：{resource.name} 已为你保留",
            {"booking_id": booking.id, "waitlist_id": item.id},
            f"waitlist:{item.id}:promoted",
        )
    return promoted


def reschedule_booking(db: Session, user: User, booking_id: int, data: BookingUpdate) -> dict:
    validate_slot(data.start_at, data.end_at)
    initial = owned_booking(db, user, booking_id, locked=False)
    resource_id = initial.resource_id
    with resource_lock(resource_id), mutation(db):
        resource = lock_resource(db, resource_id)
        item = owned_booking(db, user, booking_id)
        active_resource(resource)
        check_version(item.version, data.version)
        if item.status != "confirmed" or item.start_at <= utcnow():
            raise HTTPException(status_code=409, detail="仅未开始的有效预约可改期")
        if conflict(db, resource.id, data.start_at, data.end_at, exclude=item.id):
            raise HTTPException(status_code=409, detail="新时段存在冲突，原预约已保留")
        before = booking_dict(item, resource)
        item.start_at, item.end_at = data.start_at, data.end_at
        item.version += 1
        item.reminder_sent = False
        db.flush()
        promote_waitlist(db, resource)
        result = booking_dict(item, resource)
        notify(
            db,
            item.user_id,
            "booking_rescheduled",
            f"{resource.name} 的预约已改期",
            {"booking_id": item.id},
            f"booking:{item.id}:version:{item.version}",
        )
        audit(db, user, "reschedule_booking", "booking", item.id, before, result)
    store_booking_state(result)
    return result


def cancel_booking(db: Session, user: User, booking_id: int, version: int | None = None) -> dict:
    initial = owned_booking(db, user, booking_id, locked=False)
    resource_id = initial.resource_id
    with resource_lock(resource_id), mutation(db):
        resource = lock_resource(db, resource_id)
        item = owned_booking(db, user, booking_id)
        if item.status == "cancelled":
            return booking_dict(item, resource)
        check_version(item.version, version)
        if item.status != "confirmed" or item.start_at <= utcnow():
            raise HTTPException(status_code=409, detail="仅未开始的有效预约可以取消")
        before = booking_dict(item, resource)
        item.status = "cancelled"
        item.version += 1
        db.flush()
        promoted = promote_waitlist(db, resource)
        result = booking_dict(item, resource)
        result["promoted_booking_ids"] = promoted
        notify(
            db,
            item.user_id,
            "booking_cancelled",
            f"{resource.name} 的预约已取消",
            {"booking_id": item.id},
            f"booking:{item.id}:cancelled",
        )
        audit(db, user, "cancel_booking", "booking", item.id, before, result)
    store_booking_state(result)
    return result


def list_waitlist(db: Session, user: User) -> list[dict]:
    rows = db.execute(
        select(Waitlist, Resource)
        .join(Resource, Resource.id == Waitlist.resource_id)
        .where(Waitlist.user_id == user.id)
        .order_by(Waitlist.created_at.desc())
        .limit(500)
    ).all()
    return [waitlist_dict(item, resource) for item, resource in rows]


def join_waitlist(db: Session, user: User, data: WaitlistCreate) -> dict:
    validate_slot(data.start_at, data.end_at)
    with resource_lock(data.resource_id), mutation(db):
        resource = lock_resource(db, data.resource_id)
        active_resource(resource)
        existing = db.scalar(
            select(Waitlist).where(
                Waitlist.user_id == user.id,
                Waitlist.resource_id == data.resource_id,
                Waitlist.start_at == data.start_at,
                Waitlist.end_at == data.end_at,
                Waitlist.status == "waiting",
            )
        )
        if existing:
            return {**waitlist_dict(existing, resource), "created": False}
        if not conflict(db, data.resource_id, data.start_at, data.end_at):
            raise HTTPException(status_code=409, detail="此时段可直接预约，无需候补")
        own = db.scalar(
            select(Booking.id)
            .where(
                Booking.user_id == user.id,
                Booking.resource_id == resource.id,
                Booking.status == "confirmed",
                Booking.start_at < data.end_at,
                Booking.end_at > data.start_at,
            )
            .limit(1)
        )
        if own:
            raise HTTPException(status_code=409, detail="你已持有该资源此时段的预约")
        item = Waitlist(**data.model_dump(), user_id=user.id)
        db.add(item)
        db.flush()
        result = {**waitlist_dict(item, resource), "created": True}
        notify(
            db,
            user.id,
            "waitlist_joined",
            f"已加入 {resource.name} 的候补队列",
            {"waitlist_id": item.id},
            f"waitlist:{item.id}:joined",
        )
        audit(db, user, "join_waitlist", "waitlist", item.id, None, result)
    return result


def leave_waitlist(db: Session, user: User, entry_id: int) -> dict:
    initial = db.get(Waitlist, entry_id)
    if initial is None:
        raise HTTPException(status_code=404, detail="候补记录不存在")
    resource_id = initial.resource_id
    with resource_lock(resource_id), mutation(db):
        resource = lock_resource(db, resource_id)
        item = db.scalar(
            select(Waitlist)
            .where(Waitlist.id == entry_id)
            .execution_options(populate_existing=True)
            .with_for_update()
        )
        if item.user_id != user.id and user.role != "admin":
            raise HTTPException(status_code=403, detail="不能操作他人的候补记录")
        if item.status == "withdrawn":
            return waitlist_dict(item, resource)
        if item.status != "waiting":
            raise HTTPException(status_code=409, detail="该候补已处理，无法撤回")
        before = waitlist_dict(item, resource)
        item.status = "withdrawn"
        db.flush()
        result = waitlist_dict(item, resource)
        audit(db, user, "leave_waitlist", "waitlist", item.id, before, result)
    return result


def list_notifications(db: Session, user: User) -> list[dict]:
    return [
        notification_dict(item)
        for item in db.scalars(
            select(Notification)
            .where(Notification.user_id == user.id)
            .order_by(Notification.id.desc())
            .limit(200)
        ).all()
    ]


def mark_notification_read(db: Session, user: User, notification_id: int) -> dict:
    with mutation(db):
        item = db.scalar(
            select(Notification).where(Notification.id == notification_id).with_for_update()
        )
        if item is None:
            raise HTTPException(status_code=404, detail="通知不存在")
        if item.user_id != user.id:
            raise HTTPException(status_code=403, detail="不能读取他人的通知")
        item.read_at = item.read_at or utcnow()
        db.flush()
        result = notification_dict(item)
    return result


def analytics(db: Session, user: User, days: int = 30) -> dict:
    """Summarize newly created orders, while charts retain historical usage cohorts."""
    if user.role != "admin":
        raise HTTPException(status_code=403, detail="运营分析需要管理员权限")
    if days < 1 or days > 365:
        raise HTTPException(status_code=422, detail="分析范围必须在1至365天之间")
    now = utcnow()
    start = (now - timedelta(days=days - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    finish = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    duration = func.extract("epoch", Booking.end_at - Booking.start_at) / 3600
    condition = (Booking.start_at >= start, Booking.start_at < finish)
    orders = (Booking.created_at >= start, Booking.created_at < finish)
    # One statement gives the order counters and hours the same PostgreSQL snapshot.
    total, cancelled, booked_hours = db.execute(
        select(
            func.count(Booking.id),
            func.count(Booking.id).filter(Booking.status == "cancelled"),
            func.coalesce(func.sum(duration).filter(Booking.status != "cancelled"), 0),
        )
        .select_from(Booking)
        .where(*orders)
    ).one()
    booked_hours = float(booked_hours)
    usage_hours = float(
        db.scalar(select(func.sum(duration)).where(*condition, Booking.status != "cancelled")) or 0
    )
    resource_count = (
        db.scalar(select(func.count()).select_from(Resource).where(Resource.status == "active"))
        or 0
    )
    users = db.scalar(select(func.count()).select_from(User)) or 0
    date_expr = func.date_trunc("day", Booking.start_at)
    daily_rows = db.execute(
        select(date_expr, func.count(), func.sum(duration))
        .where(*condition, Booking.status != "cancelled")
        .group_by(date_expr)
        .order_by(date_expr)
    ).all()
    daily_lookup = {
        row[0].date().isoformat(): {
            "date": row[0].date().isoformat(),
            "bookings": row[1],
            "hours": round(float(row[2] or 0), 2),
        }
        for row in daily_rows
    }
    daily = [
        daily_lookup.get(
            (start + timedelta(days=i)).date().isoformat(),
            {"date": (start + timedelta(days=i)).date().isoformat(), "bookings": 0, "hours": 0},
        )
        for i in range(days)
    ]
    kind_rows = db.execute(
        select(Resource.kind, func.count(Booking.id), func.sum(duration))
        .join(Booking, Booking.resource_id == Resource.id)
        .where(*condition, Booking.status != "cancelled")
        .group_by(Resource.kind)
    ).all()
    popular_rows = db.execute(
        select(Resource.id, Resource.name, func.count(Booking.id), func.sum(duration))
        .join(Booking, Booking.resource_id == Resource.id)
        .where(*condition, Booking.status != "cancelled")
        .group_by(Resource.id, Resource.name)
        .order_by(func.count(Booking.id).desc(), Resource.id)
        .limit(10)
    ).all()
    hour_expr = func.extract("hour", Booking.start_at)
    hour_rows = dict(
        db.execute(
            select(hour_expr, func.count())
            .where(*condition, Booking.status != "cancelled")
            .group_by(hour_expr)
        ).all()
    )
    return {
        "summary": {
            "total_bookings": total,
            "confirmed_bookings": total - cancelled,
            "cancelled_bookings": cancelled,
            "cancellation_rate": cancelled / max(total, 1),
            "booked_hours": round(booked_hours, 2),
            "active_resources": resource_count,
            "total_users": users,
            "utilization_rate": round(usage_hours / max(resource_count * days * 24, 1), 4),
        },
        "daily": daily,
        "by_kind": [
            {"kind": row[0], "bookings": row[1], "hours": round(float(row[2] or 0), 2)}
            for row in kind_rows
        ],
        "popular": [
            {
                "resource_id": row[0],
                "name": row[1],
                "bookings": row[2],
                "hours": round(float(row[3] or 0), 2),
            }
            for row in popular_rows
        ],
        "hourly": [{"hour": hour, "bookings": hour_rows.get(hour, 0)} for hour in range(24)],
        "period": {
            "days": days,
            "start_at": iso(start),
            "end_at": iso(finish),
            "timezone": "UTC",
            "summary_cohort": "booking.created_at (includes future reservation times)",
            "chart_cohort": "booking.start_at (historical usage dates)",
            "confirmed_bookings_definition": "non-cancelled orders in the creation cohort",
            "utilization_cohort": "booking.start_at (historical usage dates)",
            "utilization_denominator": "active_resources * days * 24 hours",
        },
    }


def analytics_revision(db: Session) -> str:
    """Cheap durable hints; clients also poll to cover out-of-order commits and reconnects."""
    row = db.execute(
        select(
            select(AuditLog.id).order_by(AuditLog.id.desc()).limit(1).scalar_subquery(),
            select(Notification.id).order_by(Notification.id.desc()).limit(1).scalar_subquery(),
        )
    ).one()
    return f"{row[0] or 0}:{row[1] or 0}"

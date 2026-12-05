import asyncio
import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    HTTPException,
    Query,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.asyncio import Redis as AsyncRedis
from redis.exceptions import RedisError
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from . import services
from .agent_routes import router as agent_router
from .auth import current_user, login, register, require_admin, user_dict, user_from_token
from .cache import cache_metrics, redis_client
from .config import settings
from .db import SessionLocal, get_db
from .models import Notification, User
from .schemas import (
    BookingCreate,
    BookingUpdate,
    LoginInput,
    RegisterInput,
    ResourceCreate,
    ResourceKind,
    ResourceUpdate,
    VersionInput,
    WaitlistCreate,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.app_env == "production" and (
        len(settings.jwt_secret) < 32
        or settings.jwt_secret == "development-only-change-this-secret-before-deployment"
    ):
        raise RuntimeError("Production requires an explicit JWT_SECRET with at least 32 characters")
    yield


app = FastAPI(
    title="CampusHub API",
    version="1.0.0",
    description="校园资源预约、候补、运营分析及可审计 Agent",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)
api = APIRouter(prefix="/api")


@app.exception_handler(SQLAlchemyError)
async def database_error(request, exc):
    logger.error("Database operation failed", exc_info=exc)
    return JSONResponse(status_code=503, content={"detail": "数据库服务暂不可用，请稍后重试"})


@api.get("/health", tags=["system"])
def health(db: Session = Depends(get_db)):
    db_ok = redis_ok = False
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except SQLAlchemyError:
        db.rollback()
    try:
        redis_ok = bool(redis_client.ping())
    except RedisError:
        pass
    return JSONResponse(
        status_code=200 if db_ok else 503,
        content={
            "status": "ok" if db_ok and redis_ok else "degraded",
            "database": db_ok,
            "redis": redis_ok,
        },
    )


@api.post("/auth/register", tags=["auth"], status_code=201)
def register_user(data: RegisterInput, db: Session = Depends(get_db)):
    return register(db, data)


@api.post("/auth/login", tags=["auth"])
def login_user(data: LoginInput, db: Session = Depends(get_db)):
    return login(db, data)


@api.get("/auth/me", tags=["auth"])
def me(user: User = Depends(current_user)):
    return user_dict(user)


@api.get("/resources", tags=["resources"])
def resources(
    q: str = Query(default="", max_length=200),
    kind: ResourceKind | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return services.list_resources(db, user, q, kind, page, page_size)


@api.post("/resources", tags=["resources"], status_code=201)
def submit_resource(
    data: ResourceCreate, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return services.create_resource(db, user, data)


@api.get("/resources/{resource_id}", tags=["resources"])
def get_resource(
    resource_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    from .models import Resource

    item = db.get(Resource, resource_id)
    if item is None:
        raise HTTPException(status_code=404, detail="资源不存在")
    return services.resource_dict(item)


@api.patch("/resources/{resource_id}", tags=["resources"])
def change_resource(
    resource_id: int,
    data: ResourceUpdate,
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return services.update_resource(db, user, resource_id, data)


@api.post("/resources/{resource_id}/archive", tags=["resources"])
def archive_resource(
    resource_id: int,
    data: VersionInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return services.archive_resource(db, user, resource_id, data.version)


@api.get("/resources/{resource_id}/availability", tags=["resources"])
def resource_availability(
    resource_id: int,
    start_at: datetime,
    end_at: datetime,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return services.availability(db, resource_id, start_at, end_at)


@api.get("/bookings", tags=["bookings"])
def bookings(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.list_bookings(db, user)


@api.post("/bookings", tags=["bookings"], status_code=201)
def book(data: BookingCreate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.create_booking(db, user, data)


@api.patch("/bookings/{booking_id}", tags=["bookings"])
def reschedule(
    booking_id: int,
    data: BookingUpdate,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return services.reschedule_booking(db, user, booking_id, data)


@api.post("/bookings/{booking_id}/cancel", tags=["bookings"])
def cancel(
    booking_id: int,
    data: VersionInput,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    return services.cancel_booking(db, user, booking_id, data.version)


@api.get("/waitlist", tags=["waitlist"])
def waitlist(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.list_waitlist(db, user)


@api.post("/waitlist", tags=["waitlist"], status_code=201)
def join_queue(
    data: WaitlistCreate, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return services.join_waitlist(db, user, data)


@api.delete("/waitlist/{entry_id}", tags=["waitlist"])
def withdraw_queue(
    entry_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return services.leave_waitlist(db, user, entry_id)


@api.get("/notifications", tags=["notifications"])
def notifications(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return services.list_notifications(db, user)


@api.patch("/notifications/{notification_id}/read", tags=["notifications"])
def read_notification(
    notification_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)
):
    return services.mark_notification_read(db, user, notification_id)


@api.get("/analytics", tags=["analytics"])
def operations(
    days: int = Query(default=30, ge=1, le=365),
    user: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return services.analytics(db, user, days)


@api.get("/admin/cache-metrics", tags=["analytics"])
def cache_statistics(user: User = Depends(require_admin)):
    return cache_metrics()


def websocket_user(token: str) -> tuple[int, int]:
    with SessionLocal() as db:
        user = user_from_token(db, token)
        max_id = (
            db.scalar(
                select(Notification.id)
                .where(Notification.user_id == user.id)
                .order_by(Notification.id.desc())
                .limit(1)
            )
            or 0
        )
        return user.id, max_id


def websocket_notifications(user_id: int, after: int) -> list[dict]:
    with SessionLocal() as db:
        return [
            services.notification_dict(item)
            for item in db.scalars(
                select(Notification)
                .where(Notification.user_id == user_id, Notification.id > after)
                .order_by(Notification.id)
                .limit(200)
            ).all()
        ]


def websocket_analytics_revision(user_id: int) -> str | None:
    with SessionLocal() as db:
        user = db.get(User, user_id)
        if user is None or user.role != "admin":
            return None
        return services.analytics_revision(db)


@api.websocket("/ws")
async def notification_socket(socket: WebSocket):
    """Authenticate first frame; durable DB catch-up makes Redis outages recoverable."""
    origin = socket.headers.get("origin")
    if origin and origin not in settings.origins:
        await socket.close(code=1008)
        return
    await socket.accept()
    redis = pubsub = None
    try:
        message = await asyncio.wait_for(socket.receive_json(), timeout=10)
        token = message.get("token", "")
        user_id, after = await asyncio.to_thread(websocket_user, token)
        revision = await asyncio.to_thread(websocket_analytics_revision, user_id)
        last_analytics_check = time.monotonic()
        await socket.send_json({"type": "connected"})
        try:
            redis = AsyncRedis.from_url(
                settings.redis_url, decode_responses=True, socket_connect_timeout=0.4
            )
            pubsub = redis.pubsub()
            await pubsub.subscribe(f"campushub:notifications:{user_id}")
        except RedisError:
            pubsub = None
        ticks = 0
        while True:
            if pubsub is not None:
                try:
                    await pubsub.get_message(ignore_subscribe_messages=True, timeout=0.8)
                except RedisError:
                    await pubsub.aclose()
                    pubsub = None
            else:
                await asyncio.sleep(0.8)
            items = await asyncio.to_thread(websocket_notifications, user_id, after)
            for item in items:
                await socket.send_json({"type": "notification", "notification": item})
                after = max(after, item["id"])
            if revision is not None and time.monotonic() - last_analytics_check >= 3:
                current = await asyncio.to_thread(websocket_analytics_revision, user_id)
                if current is not None and current != revision:
                    await socket.send_json({"type": "analytics_changed"})
                revision = current
                last_analytics_check = time.monotonic()
            ticks += 1
            if ticks % 30 == 0:
                await asyncio.to_thread(websocket_user, token)
                await socket.send_json({"type": "heartbeat"})
    except (HTTPException, asyncio.TimeoutError, ValueError, AttributeError):
        await socket.close(code=1008)
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        if pubsub is not None:
            await pubsub.aclose()
        if redis is not None:
            await redis.aclose()


app.include_router(api)
app.include_router(agent_router, prefix="/api")

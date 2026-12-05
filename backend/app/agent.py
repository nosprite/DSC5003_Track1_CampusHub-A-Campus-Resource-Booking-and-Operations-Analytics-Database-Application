"""A constrained LangGraph agent whose tools reuse the HTTP service layer.

The demo interpreter is intentionally bounded and is labelled in every response.
LLM mode uses structured output; neither mode can issue SQL or choose an actor.
"""

import re
from datetime import datetime, timedelta
from typing import Literal, TypedDict
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import services
from .config import settings
from .models import AuditLog, Booking, Resource, User
from .schemas import BookingCreate, BookingUpdate, ResourceCreate, WaitlistCreate

HELP = (
    "可以试试：搜索自习室；查询我的预约；预约资源#1 明天14:00-15:00；"
    "改期预约#12 明天16:00-17:00；取消预约#12；"
    "候补资源#1 明天14:00-15:00；查询通知；"
    "提交资源 名称=共享相机 类型=设备 位置=图书馆 容量=1。"
    "时间按 Asia/Shanghai 解释，也支持 YYYY-MM-DD 日期。"
)
Action = Literal[
    "search",
    "bookings",
    "book",
    "reschedule",
    "cancel",
    "waitlist",
    "submit",
    "notifications",
    "help",
]


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Action
    q: str = ""
    kind: Literal["study_room", "meeting_room", "equipment"] | None = None
    resource_id: int | None = Field(default=None, gt=0)
    booking_id: int | None = Field(default=None, gt=0)
    start_at: str | None = None
    end_at: str | None = None
    name: str | None = None
    location: str | None = None
    capacity: int | None = Field(default=None, ge=1, le=500)
    description: str = ""


class ChatInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    message: str = Field(min_length=1, max_length=3000)
    request_id: str = Field(default_factory=lambda: str(uuid4()), min_length=8, max_length=80)


class AgentState(TypedDict, total=False):
    message: str
    intent: Intent
    result: dict | list
    reply: str
    trace: list[str]


def infer_kind(message: str) -> str | None:
    for term, kind in [("自习", "study_room"), ("会议", "meeting_room"), ("设备", "equipment")]:
        if term in message:
            return kind
    return None


def parse_slot(message: str, now: datetime | None = None) -> dict:
    if re.search(r"\d{4}-\d{2}-\d{2}T", message):
        explicit = re.findall(
            r"\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d"
            r"(?::[0-5]\d(?:\.\d{1,6})?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)(?![\d:.])",
            message,
        )
        if len(explicit) != 2:
            raise HTTPException(422, "请提供两个带时区的 ISO 日期时间，明确开始和结束时间")
        try:
            start, end = [datetime.fromisoformat(value) for value in explicit]
        except ValueError as exc:
            raise HTTPException(422, "ISO 日期时间无效") from exc
        return {"start_at": start.isoformat(), "end_at": end.isoformat()}
    now = now or datetime.now(ZoneInfo("Asia/Shanghai"))
    date_match = re.search(r"\d{4}-\d{2}-\d{2}", message)
    day = now.date()
    if date_match:
        try:
            day = datetime.strptime(date_match.group(), "%Y-%m-%d").date()
        except ValueError as exc:
            raise HTTPException(422, "日期无效") from exc
    elif "后天" in message:
        day += timedelta(days=2)
    elif "明天" in message:
        day += timedelta(days=1)
    times = re.findall(r"(?<!\d)(\d{1,2}):([0-5]\d)(?!\d)", message)
    if len(times) != 2:
        raise HTTPException(422, "请提供开始和结束时间，例如 明天14:00-15:00")
    try:
        start, end = [
            datetime(day.year, day.month, day.day, int(h), int(m), tzinfo=ZoneInfo("Asia/Shanghai"))
            for h, m in times
        ]
    except ValueError as exc:
        raise HTTPException(422, "小时必须在 00 到 23 之间") from exc
    return {"start_at": start.isoformat(), "end_at": end.isoformat()}


def parse_demo(message: str) -> Intent:
    """Recognize explicit commands; missing IDs never become guessed writes."""
    kind = infer_kind(message)
    if message.startswith("提交资源"):
        fields = dict(re.findall(r"(名称|类型|位置|容量|描述)\s*[=＝]\s*([^\s]+)", message))
        try:
            return Intent(
                action="submit",
                name=fields["名称"],
                location=fields["位置"],
                kind=infer_kind(fields["类型"]),
                capacity=int(fields["容量"]),
                description=fields.get("描述", ""),
            )
        except (KeyError, ValueError) as exc:
            raise HTTPException(422, "提交资源需要名称、类型、位置、容量。" + HELP) from exc
    if "取消" in message or "改期" in message:
        match = re.search(r"预约\s*[#＃]?\s*(\d+)", message)
        if not match:
            raise HTTPException(422, "请明确预约编号，例如 取消预约#12")
        action = "cancel" if "取消" in message else "reschedule"
        slot = parse_slot(message) if action == "reschedule" else {}
        return Intent(action=action, booking_id=int(match[1]), **slot)
    if "候补" in message or re.search(r"预约\s*资源", message):
        match = re.search(r"资源\s*[#＃]?\s*(\d+)", message)
        if not match:
            raise HTTPException(422, "请明确资源编号，例如 候补资源#1 明天14:00-15:00")
        return Intent(
            action="waitlist" if "候补" in message else "book",
            resource_id=int(match[1]),
            **parse_slot(message),
        )
    if "预约" in message and any(s in message for s in ["查询", "我的", "查看"]):
        return Intent(action="bookings")
    if "通知" in message:
        return Intent(action="notifications")
    if any(s in message for s in ["搜索", "查找", "找", "检索"]):
        q = re.sub(r"^(搜索|查找|找|检索)\s*", "", message).strip()
        if kind and q in ["自习室", "会议室", "设备", "共享设备"]:
            q = ""
        return Intent(action="search", q=q, kind=kind)
    return Intent(action="help")


def parse_intent(message: str) -> Intent:
    if settings.agent_mode == "demo":
        return parse_demo(message)
    if settings.agent_mode != "llm" or not settings.openai_api_key:
        raise HTTPException(503, "LLM 模式需要配置 OPENAI_API_KEY；可使用 AGENT_MODE=demo")
    from langchain_openai import ChatOpenAI

    client = ChatOpenAI(
        model=settings.openai_model,
        api_key=settings.openai_api_key,
        temperature=0,
        timeout=20,
        max_retries=1,
    )
    clock = datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
    try:
        return client.with_structured_output(Intent).invoke(
            [
                (
                    "system",
                    "你是校园资源预约助手。只解析用户意图，不能猜资源或预约编号。"
                    "缺字段时使用help。禁止任意SQL、执行代码或代替其他用户。"
                    "时间必须带+08:00时区。当前时间：" + clock + "。" + HELP,
                ),
                ("human", message),
            ]
        )
    except Exception as exc:
        raise HTTPException(503, "智能模型暂时不可用，请使用预约页面或稍后重试") from exc


def _own_booking(db: Session, user: User, booking_id: int | None) -> dict:
    booking = db.get(Booking, booking_id)
    if booking is None or booking.user_id != user.id:
        raise HTTPException(404, "未找到本人的预约")
    return services.booking_dict(booking, db.get(Resource, booking.resource_id))


def _tools(db: Session, user: User, audit: AuditLog) -> dict[str, StructuredTool]:
    def search(q: str = "", kind: str | None = None) -> dict:
        """Search accessible campus resources."""
        return services.list_resources(db, user, q=q, kind=kind)

    def bookings() -> list:
        """List the authenticated user's bookings."""
        return services.list_bookings(db, user)

    def book(resource_id: int, start_at: str, end_at: str) -> dict:
        """Book an explicit resource and timezone-aware interval."""
        return services.create_booking(
            db,
            user,
            BookingCreate(
                resource_id=resource_id,
                start_at=start_at,
                end_at=end_at,
                idempotency_key=f"agent-operation-{audit.id}",
            ),
        )

    def reschedule(booking_id: int, start_at: str, end_at: str) -> dict:
        """Move an owned booking, retaining its original slot on conflict."""
        before = _own_booking(db, user, booking_id)
        audit.before_data = before
        db.commit()
        return services.reschedule_booking(
            db,
            user,
            booking_id,
            BookingUpdate(
                start_at=start_at,
                end_at=end_at,
                version=before["version"],
            ),
        )

    def cancel(booking_id: int) -> dict:
        """Cancel an owned booking and atomically promote eligible waiters."""
        before = _own_booking(db, user, booking_id)
        audit.before_data = before
        db.commit()
        return services.cancel_booking(db, user, booking_id, version=before["version"])

    def waitlist(resource_id: int, start_at: str, end_at: str) -> dict:
        """Join the FIFO waitlist for an explicit occupied interval."""
        result = services.join_waitlist(
            db,
            user,
            WaitlistCreate(
                resource_id=resource_id,
                start_at=start_at,
                end_at=end_at,
            ),
        )
        audit.before_data = {"preexisting": not result["created"]}
        db.commit()
        return result

    def submit(name: str, kind: str, location: str, capacity: int, description: str = "") -> dict:
        """Submit a resource as the authenticated owner."""
        return services.create_resource(
            db,
            user,
            ResourceCreate(
                name=name,
                kind=kind,
                location=location,
                capacity=capacity,
                description=description,
            ),
        )

    def notifications() -> list:
        """Read the current user's notification inbox."""
        return services.list_notifications(db, user)

    return {
        function.__name__: StructuredTool.from_function(function)
        for function in [
            search,
            bookings,
            book,
            reschedule,
            cancel,
            waitlist,
            submit,
            notifications,
        ]
    }


def operation_dict(log: AuditLog) -> dict:
    return {
        "id": log.id,
        "action": log.action,
        "status": log.status,
        "input_data": log.input_data,
        "before_data": log.before_data,
        "after_data": log.after_data,
        "error": log.error,
        "created_at": log.created_at.isoformat(),
        "rollback_supported": log.action in {"book", "reschedule", "submit", "waitlist"}
        and log.status == "succeeded",
    }


def result_reply(action: str, result: dict | list) -> str:
    """Describe business records directly while retaining the structured API contract."""
    kinds = {"study_room": "自习室", "meeting_room": "会议室", "equipment": "共享设备"}
    if action == "help":
        return HELP
    if action == "search":
        items = result["items"]
        if not items:
            return "没有找到符合条件的资源，请换个关键词或资源类型。"
        lines = [f"找到 {result['total']} 项资源，可点击资源卡片选择预约时段并确认："]
        for item in items:
            kind = kinds.get(item["kind"], item["kind"])
            lines.append(
                f"资源 #{item['id']} · {item['name']} · {kind} · {item['location']}"
                f" · 容量 {item['capacity']}"
            )
        if result["total"] > len(items):
            lines.append(f"当前展示前 {len(items)} 项，可缩小搜索范围查看其他资源。")
        return "\n".join(lines)
    if action == "bookings":
        if not result:
            return "你目前没有预约记录，可以先搜索资源并选择合适的时段。"
        statuses = {"confirmed": "已确认", "cancelled": "已取消", "completed": "已完成"}
        lines = [f"已查询到 {len(result)} 条预约记录，以下时间均为北京时间（Asia/Shanghai）："]
        for item in result[:20]:
            start, end = [
                datetime.fromisoformat(item[key]).astimezone(ZoneInfo("Asia/Shanghai"))
                for key in ("start_at", "end_at")
            ]
            status = statuses.get(item["status"], item["status"])
            lines.append(
                f"预约 #{item['id']} · {item['resource_name']}（资源 #{item['resource_id']}）"
                f" · {item['location']} · {start:%Y-%m-%d %H:%M} 至 {end:%Y-%m-%d %H:%M}"
                f" · {status}"
            )
        if len(result) > 20:
            lines.append("文字摘要展示最近 20 条，完整记录请查看下方预约卡片或「我的预约」。")
        return "\n".join(lines)
    if action == "notifications":
        return f"已查询到 {len(result)} 条通知。"
    labels = {
        "book": "预约已确认",
        "reschedule": "预约已改期",
        "cancel": "预约已取消",
        "waitlist": "已加入候补",
        "submit": "资源已提交",
    }
    return f"{labels[action]}，编号 #{result['id']}。"


def run_chat(db: Session, user: User, request: ChatInput) -> dict:
    request_key = f"agent:{user.id}:{request.request_id}"
    existing = db.scalar(select(AuditLog).where(AuditLog.request_id == request_key))
    if existing:
        if existing.input_data.get("message") != request.message:
            raise HTTPException(409, "此 request_id 已用于不同指令")
        if existing.status != "succeeded":
            raise HTTPException(409, "该操作尚未成功；请先核对操作记录")
        return existing.after_data["response"]
    audit = AuditLog(
        user_id=user.id,
        source="agent",
        action="interpret",
        status="running",
        input_data={"message": request.message},
        request_id=request_key,
    )
    db.add(audit)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "指令正在处理，请查询操作记录") from exc
    tools = _tools(db, user, audit)

    def plan(state: AgentState) -> dict:
        intent = parse_intent(state["message"])
        audit.action = intent.action
        audit.input_data = {**audit.input_data, "intent": intent.model_dump()}
        db.commit()
        return {"intent": intent, "trace": ["interpret", "validate"]}

    def execute(state: AgentState) -> dict:
        intent = state["intent"]
        if intent.action == "help":
            return {"result": {}, "trace": state["trace"] + ["help"]}
        chosen = tools[intent.action]
        values = intent.model_dump(exclude_none=True)
        args = {k: v for k, v in values.items() if k in chosen.args}
        result = chosen.invoke(args)
        return {"result": result, "trace": state["trace"] + [chosen.name, "verify"]}

    def format_reply(state: AgentState) -> dict:
        return {"reply": result_reply(state["intent"].action, state["result"])}

    graph = StateGraph(AgentState)
    graph.add_node("plan", plan)
    graph.add_node("execute", execute)
    graph.add_node("format", format_reply)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "execute")
    graph.add_edge("execute", "format")
    graph.add_edge("format", END)
    try:
        state = graph.compile().invoke({"message": request.message})
        result = state["result"]
        response = {
            "reply": state["reply"],
            "operation_id": audit.id,
            "action": state["intent"].action,
            "result": result,
            "mode": settings.agent_mode,
            "trace": state["trace"],
        }
        audit.status = "succeeded"
        audit.after_data = {"result": result, "response": response}
        if isinstance(result, dict) and "id" in result:
            audit.entity_id = result["id"]
            audit.entity_type = {"submit": "resource", "waitlist": "waitlist"}.get(
                audit.action, "booking"
            )
            audit.version = result.get("version", 1)
        db.commit()
        return response
    except (HTTPException, ValidationError) as exc:
        db.rollback()
        audit.status = "failed"
        audit.error = str(exc.detail) if isinstance(exc, HTTPException) else str(exc)
        db.commit()
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(422, "指令参数不完整或格式错误。" + HELP) from exc
    except Exception as exc:
        db.rollback()
        audit.status = "needs_review"
        audit.error = type(exc).__name__ + ": " + str(exc)[:500]
        db.commit()
        raise HTTPException(503, f"操作结果需要核对，请检查操作记录 #{audit.id}") from exc


def rollback_operation(db: Session, user: User, operation_id: int) -> dict:
    log = db.scalar(
        select(AuditLog)
        .where(
            AuditLog.id == operation_id,
            AuditLog.user_id == user.id,
            AuditLog.source == "agent",
        )
        .with_for_update()
    )
    if log is None:
        raise HTTPException(404, "操作记录不存在")
    if log.status == "rolled_back":
        return {"operation_id": log.id, "status": "rolled_back", "idempotent_replay": True}
    if log.status != "succeeded" or log.action not in {"book", "reschedule", "submit", "waitlist"}:
        raise HTTPException(409, "此操作不支持自动恢复；取消可能已触发候补晋升，请重新预约")
    # Claim under the row lock before invoking a service that owns its own transaction.
    log.status = "rolling_back"
    db.commit()
    try:
        if log.action in {"book", "reschedule"}:
            current = _own_booking(db, user, log.entity_id)
            if current["version"] != log.version or current["status"] != "confirmed":
                raise HTTPException(409, "预约已发生后续变更，自动恢复已拒绝")
            if log.action == "book":
                compensation = services.cancel_booking(db, user, log.entity_id, version=log.version)
            else:
                before = log.before_data
                compensation = services.reschedule_booking(
                    db,
                    user,
                    log.entity_id,
                    BookingUpdate(
                        start_at=before["start_at"],
                        end_at=before["end_at"],
                        version=log.version,
                    ),
                )
        elif log.action == "submit":
            compensation = services.archive_resource(db, user, log.entity_id, version=log.version)
        elif log.before_data and log.before_data.get("preexisting"):
            compensation = {
                "id": log.entity_id,
                "unchanged": True,
                "reason": "该候补在此指令前已存在，保持原记录",
            }
        else:
            entry = next(
                (w for w in services.list_waitlist(db, user) if w["id"] == log.entity_id), None
            )
            if entry is None or entry["status"] != "waiting":
                raise HTTPException(409, "候补已晋升或变更，无法自动撤回")
            compensation = services.leave_waitlist(db, user, log.entity_id)
        log.status = "rolled_back"
        log.after_data = {**log.after_data, "compensation": compensation}
        db.add(
            AuditLog(
                user_id=user.id,
                source="agent",
                action="rollback",
                status="succeeded",
                input_data={"operation_id": log.id},
                after_data={"result": compensation},
                entity_type=log.entity_type,
                entity_id=log.entity_id,
            )
        )
        db.commit()
        return {"operation_id": log.id, "status": "rolled_back", "result": compensation}
    except HTTPException as exc:
        db.rollback()
        log.status = "succeeded"
        db.add(
            AuditLog(
                user_id=user.id,
                source="agent",
                action="rollback",
                status="failed",
                input_data={"operation_id": log.id},
                error=str(exc.detail),
            )
        )
        db.commit()
        raise
    except Exception as exc:
        db.rollback()
        log.status = "needs_review"
        log.error = "rollback: " + type(exc).__name__
        db.commit()
        raise HTTPException(503, "恢复结果需要人工核对，操作日志已保留") from exc

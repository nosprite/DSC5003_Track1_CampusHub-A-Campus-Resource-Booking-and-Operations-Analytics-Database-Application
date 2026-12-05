from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from .agent import ChatInput, operation_dict, rollback_operation, run_chat
from .auth import current_user
from .db import get_db
from .models import AuditLog, User

router = APIRouter(prefix="/agent", tags=["Agent"])


@router.post("/chat")
def chat(data: ChatInput, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return run_chat(db, user, data)


@router.get("/operations")
def operations(db: Session = Depends(get_db), user: User = Depends(current_user)):
    logs = db.scalars(
        select(AuditLog)
        .where(
            AuditLog.user_id == user.id,
            AuditLog.source == "agent",
        )
        .order_by(AuditLog.id.desc())
        .limit(100)
    )
    return [operation_dict(log) for log in logs]


@router.post("/operations/{operation_id}/rollback")
def rollback(operation_id: int, db: Session = Depends(get_db), user: User = Depends(current_user)):
    return rollback_operation(db, user, operation_id)

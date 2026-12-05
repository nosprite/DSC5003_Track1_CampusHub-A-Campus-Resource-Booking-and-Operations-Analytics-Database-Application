from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.agent import parse_demo, parse_slot
from app.db import SessionLocal
from app.models import AuditLog


def test_demo_interpreter_dates_and_no_guessed_writes():
    now = datetime(2026, 11, 14, 12, tzinfo=ZoneInfo("Asia/Shanghai"))
    assert parse_slot("明天14:00-15:00", now)["start_at"] == "2026-11-15T14:00:00+08:00"
    assert parse_slot("后天14:00-15:00", now)["start_at"].startswith("2026-11-16")
    assert parse_slot("2027-01-02 09:00-10:00", now)["start_at"].startswith("2027-01-02")
    assert parse_demo("帮我订最好的房间").action == "help"
    assert parse_demo("搜索会议室").kind == "meeting_room"
    assert parse_demo("搜索设备").kind == "equipment"
    assert parse_demo("查询我的预约").action == "bookings"
    assert parse_demo("查询通知").action == "notifications"
    assert parse_demo("取消预约#12").booking_id == 12
    assert parse_demo("改期预约#12 明天14:00-15:00").action == "reschedule"
    assert parse_demo("候补资源#4 明天14:00-15:00").action == "waitlist"
    for message in [
        "取消预约",
        "候补",
        "提交资源 名称=相机",
        "预约资源#1 明天14:00",
        "改期预约#1 明天24:00-25:00",
        "预约资源#1 2026-99-99 14:00-15:00",
    ]:
        with pytest.raises(HTTPException):
            parse_demo(message)


def test_agent_search_and_idempotent_request(client, actors, resource):
    headers = actors["alice"]["headers"]
    payload = {"message": "搜索自习室", "request_id": str(uuid4())}
    response = client.post("/api/agent/chat", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["mode"] == "demo" and result["result"]["total"] == 1
    assert result["trace"] == ["interpret", "validate", "search", "verify"]
    assert client.post("/api/agent/chat", json=payload, headers=headers).json() == result
    assert (
        client.post(
            "/api/agent/chat", json={**payload, "message": "查询通知"}, headers=headers
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"/api/agent/operations/{result['operation_id']}/rollback", headers=headers
        ).status_code
        == 409
    )
    assert client.get("/api/agent/operations", headers=headers).json()[0]["status"] == "succeeded"
    assert client.get("/api/agent/operations", headers=actors["bob"]["headers"]).json() == []


def test_agent_book_rollback_and_ownership(client, actors, resource):
    headers = actors["alice"]["headers"]
    body = {"message": f"预约资源#{resource} 明天14:00-15:00"}
    response = client.post("/api/agent/chat", json=body, headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    operation_id = result["operation_id"]
    assert result["result"]["status"] == "confirmed"
    assert (
        client.post(
            f"/api/agent/operations/{operation_id}/rollback", headers=actors["bob"]["headers"]
        ).status_code
        == 404
    )
    restored = client.post(f"/api/agent/operations/{operation_id}/rollback", headers=headers)
    assert restored.status_code == 200, restored.text
    assert restored.json()["result"]["status"] == "cancelled"
    assert client.post(f"/api/agent/operations/{operation_id}/rollback", headers=headers).json()[
        "idempotent_replay"
    ]


def test_agent_failed_conflict_audited(client, actors, resource):
    body = {"message": f"预约资源#{resource} 明天14:00-15:00"}
    assert (
        client.post("/api/agent/chat", json=body, headers=actors["alice"]["headers"]).status_code
        == 200
    )
    response = client.post("/api/agent/chat", json=body, headers=actors["bob"]["headers"])
    assert response.status_code == 409
    with SessionLocal() as db:
        assert (
            db.scalar(
                select(AuditLog).where(
                    AuditLog.user_id == actors["bob"]["id"], AuditLog.source == "agent"
                )
            ).status
            == "failed"
        )


def test_agent_reschedule_restore_and_stale_rejection(client, actors, resource):
    headers = actors["alice"]["headers"]
    original = client.post(
        "/api/agent/chat", json={"message": f"预约资源#{resource} 明天14:00-15:00"}, headers=headers
    ).json()
    booking_id = original["result"]["id"]
    change = client.post(
        "/api/agent/chat",
        json={"message": f"改期预约#{booking_id} 后天16:00-17:00"},
        headers=headers,
    )
    assert change.status_code == 200, change.text
    assert (
        client.post(
            f"/api/agent/operations/{original['operation_id']}/rollback", headers=headers
        ).status_code
        == 409
    )
    restored = client.post(
        f"/api/agent/operations/{change.json()['operation_id']}/rollback", headers=headers
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["result"]["start_at"] == original["result"]["start_at"]
    cancelled = client.post(
        "/api/agent/chat", json={"message": f"取消预约#{booking_id}"}, headers=headers
    )
    assert cancelled.status_code == 200
    assert (
        client.post(
            f"/api/agent/operations/{cancelled.json()['operation_id']}/rollback", headers=headers
        ).status_code
        == 409
    )


def test_agent_submit_archive_and_read_tools(client, actors):
    headers = actors["alice"]["headers"]
    response = client.post(
        "/api/agent/chat",
        json={"message": "提交资源 名称=共享相机 类型=设备 位置=图书馆 容量=1"},
        headers=headers,
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["result"]["kind"] == "equipment"
    assert (
        client.post(
            f"/api/agent/operations/{result['operation_id']}/rollback", headers=headers
        ).json()["result"]["status"]
        == "archived"
    )
    for message in ["查询我的预约", "查询通知", "你好"]:
        assert (
            client.post("/api/agent/chat", json={"message": message}, headers=headers).status_code
            == 200
        )


def test_agent_waitlist_restore_and_failed_input(client, actors, resource):
    body = {"message": f"预约资源#{resource} 明天14:00-15:00"}
    assert (
        client.post("/api/agent/chat", json=body, headers=actors["alice"]["headers"]).status_code
        == 200
    )
    headers = actors["bob"]["headers"]
    response = client.post(
        "/api/agent/chat", json={"message": f"候补资源#{resource} 明天14:00-15:00"}, headers=headers
    )
    assert response.status_code == 200, response.text
    operation = response.json()["operation_id"]
    assert (
        client.post(f"/api/agent/operations/{operation}/rollback", headers=headers).json()[
            "result"
        ]["status"]
        == "withdrawn"
    )
    assert (
        client.post(
            "/api/agent/chat", json={"message": "取消预约#99999"}, headers=headers
        ).status_code
        == 404
    )
    assert (
        client.post("/api/agent/chat", json={"message": "改期预约#1"}, headers=headers).status_code
        == 422
    )


def test_agent_replaying_existing_waitlist_does_not_remove_it(client, actors, resource):
    assert (
        client.post(
            "/api/agent/chat",
            json={"message": f"预约资源#{resource} 明天14:00-15:00"},
            headers=actors["alice"]["headers"],
        ).status_code
        == 200
    )
    headers = actors["bob"]["headers"]
    command = {"message": f"候补资源#{resource} 明天14:00-15:00"}
    first = client.post("/api/agent/chat", json=command, headers=headers).json()
    second = client.post("/api/agent/chat", json=command, headers=headers).json()
    assert first["result"]["id"] == second["result"]["id"]
    assert client.post(
        f"/api/agent/operations/{second['operation_id']}/rollback", headers=headers
    ).json()["result"]["unchanged"]
    assert client.get("/api/waitlist", headers=headers).json()[0]["status"] == "waiting"


def test_llm_adapter_structured_output_and_unavailable_key(client, actors, resource, monkeypatch):
    from unittest.mock import patch

    from app.agent import Intent
    from app.config import settings

    monkeypatch.setattr(settings, "agent_mode", "llm")
    monkeypatch.setattr(settings, "openai_api_key", "")
    headers = actors["alice"]["headers"]
    assert (
        client.post(
            "/api/agent/chat", json={"message": "找一个学习空间"}, headers=headers
        ).status_code
        == 503
    )
    monkeypatch.setattr(settings, "openai_api_key", "synthetic-test-key")
    with patch("langchain_openai.ChatOpenAI") as provider:
        provider.return_value.with_structured_output.return_value.invoke.return_value = Intent(
            action="search", kind="study_room"
        )
        response = client.post(
            "/api/agent/chat", json={"message": "我想找个自习空间"}, headers=headers
        )
        assert response.status_code == 200 and response.json()["result"]["total"] == 1
        assert response.json()["mode"] == "llm"
        provider.return_value.with_structured_output.return_value.invoke.side_effect = TimeoutError
        assert (
            client.post(
                "/api/agent/chat", json={"message": "模型超时"}, headers=headers
            ).status_code
            == 503
        )

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException

from app.agent import parse_demo, parse_slot, result_reply


def test_explicit_agent_slots_preserve_timezones_and_cross_day():
    command = "预约资源#1 2027-01-02T23:30:00+08:00 至 2027-01-03T00:30:00+08:00"
    intent = parse_demo(command)
    assert intent.action == "book"
    assert intent.start_at == "2027-01-02T23:30:00+08:00"
    assert intent.end_at == "2027-01-03T00:30:00+08:00"
    slot = parse_slot("候补资源#1 2027-01-02T15:30:00.000Z-2027-01-02T16:30:00.000Z")
    assert datetime.fromisoformat(slot["start_at"]).hour == 15
    assert datetime.fromisoformat(slot["end_at"]).hour == 16
    fullwidth = parse_slot("2027-01-02T15:30:00Z～2027-01-03T16:30:00Z")
    assert fullwidth["end_at"].startswith("2027-01-03")
    for invalid in [
        "2027-01-02T15:30:00 至 2027-01-02T16:30:00",
        "2027-01-02T15:30:00Z",
        "2027-99-02T15:30:00Z 至 2027-01-02T16:30:00Z",
        "2027-02-30T15:30:00Z 至 2027-03-01T16:30:00Z",
        "2027-01-02T25:30:00Z 至 2027-01-03T16:30:00Z",
        "2027-01-02T15:30:00+08:99 至 2027-01-02T16:30:00+08:00",
    ]:
        with pytest.raises(HTTPException) as error:
            parse_slot(invalid)
        assert error.value.status_code == 422


def test_search_reply_exposes_selectable_resource_details(client, actors, resource):
    response = client.post(
        "/api/agent/chat",
        headers=actors["alice"]["headers"],
        json={"message": "搜索自习室"},
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["action"] == "search"
    assert data["result"]["items"][0]["id"] == resource
    for text in [f"资源 #{resource}", "静思自习室", "图书馆 3F", "容量 6", "选择预约时段"]:
        assert text in data["reply"]


def test_agent_explicit_cross_day_booking_preserves_selected_interval(client, actors, resource):
    start = (datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=2)).replace(
        hour=23, minute=30, second=0, microsecond=0
    )
    end = start + timedelta(hours=1)
    response = client.post(
        "/api/agent/chat",
        headers=actors["alice"]["headers"],
        json={"message": f"预约资源#{resource} {start.isoformat()} 至 {end.isoformat()}"},
    )
    assert response.status_code == 200, response.text
    result = response.json()["result"]
    assert result["start_at"] == start.astimezone(timezone.utc).isoformat()
    assert result["end_at"] == end.astimezone(timezone.utc).isoformat()


def test_booking_reply_exposes_local_time_location_and_cancellation(
    client, actors, resource, slot, book
):
    booking = book().json()
    headers = actors["alice"]["headers"]
    request = {"message": "查看我的预约"}
    response = client.post("/api/agent/chat", headers=headers, json=request)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["action"] == "bookings"
    assert data["result"][0]["location"] == "图书馆 3F"
    assert data["result"][0]["resource_id"] == resource
    for text in ["1 条预约记录", f"预约 #{booking['id']}", "静思自习室", "图书馆 3F", "已确认"]:
        assert text in data["reply"]
    for field in ["start_at", "end_at"]:
        local = datetime.fromisoformat(slot[field]).astimezone(ZoneInfo("Asia/Shanghai"))
        assert local.strftime("%Y-%m-%d %H:%M") in data["reply"]
    cancelled = client.post(
        f"/api/bookings/{booking['id']}/cancel",
        headers=headers,
        json={"version": booking["version"]},
    )
    assert cancelled.status_code == 200, cancelled.text
    after = client.post("/api/agent/chat", headers=headers, json=request).json()
    assert "已取消" in after["reply"]


def test_empty_agent_queries_are_actionable(client, actors):
    for message, expected in [
        ("搜索共享设备", "没有找到符合条件的资源"),
        ("查看我的预约", "你目前没有预约记录"),
    ]:
        response = client.post(
            "/api/agent/chat", headers=actors["alice"]["headers"], json={"message": message}
        )
        assert response.status_code == 200, response.text
        assert expected in response.json()["reply"]


def test_agent_summaries_disclose_pagination_and_limit():
    resource = {
        "id": 1,
        "name": "相机",
        "kind": "equipment",
        "location": "共享中心",
        "capacity": 1,
    }
    search = result_reply("search", {"total": 21, "items": [resource]})
    assert "找到 21 项资源" in search
    assert "当前展示前 1 项" in search
    booking = {
        "id": 2,
        "resource_id": 1,
        "resource_name": "相机",
        "location": "共享中心",
        "start_at": "2027-01-02T15:30:00Z",
        "end_at": "2027-01-02T16:30:00Z",
        "status": "completed",
    }
    reply = result_reply("bookings", [booking] * 21)
    assert "21 条预约记录" in reply
    assert "最近 20 条" in reply
    assert "2027-01-02 23:30 至 2027-01-03 00:30" in reply
    assert "已完成" in reply

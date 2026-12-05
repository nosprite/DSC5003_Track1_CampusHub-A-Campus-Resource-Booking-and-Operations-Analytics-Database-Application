"""Exercise the reported bugs against deployed HTTP and administrator WebSocket."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from websockets.sync.client import connect


def run(base_url: str, origin: str) -> dict:
    evidence = {"executed_at": datetime.now(UTC).isoformat(), "base_url": base_url}
    marker = uuid4().hex[:8]

    def checked(response, status=200):
        if response.status_code != status:
            raise RuntimeError(
                f"{response.request.url.path}: {response.status_code} {response.text}"
            )
        return response.json()

    def changed(socket):
        deadline = datetime.now(UTC) + timedelta(seconds=12)
        while datetime.now(UTC) < deadline:
            event = json.loads(socket.recv(timeout=12))
            if event["type"] == "analytics_changed":
                return event
        raise RuntimeError("管理员未收到统计变更事件")

    with httpx.Client(base_url=base_url, timeout=15) as client:
        admin = checked(
            client.post(
                "/api/auth/login",
                json={"email": "admin@campus.edu", "password": "Admin123!"},
            )
        )
        student = checked(
            client.post(
                "/api/auth/register",
                json={
                    "name": f"BUG验收{marker}",
                    "email": f"bug-{marker}@example.edu",
                    "password": "BugCheck123!",
                },
            ),
            201,
        )
        admin_headers = {"Authorization": f"Bearer {admin['access_token']}"}
        student_headers = {"Authorization": f"Bearer {student['access_token']}"}
        resource = checked(
            client.post(
                "/api/resources",
                headers=admin_headers,
                json={
                    "name": f"回归设备{marker}",
                    "kind": "equipment",
                    "location": "BUG验收实验室 3F",
                    "capacity": 1,
                },
            ),
            201,
        )
        booking = None

        def chat(message):
            return checked(
                client.post(
                    "/api/agent/chat",
                    headers=student_headers,
                    json={"message": message, "request_id": str(uuid4())},
                )
            )

        def summary():
            return checked(client.get("/api/analytics?days=30", headers=admin_headers))[
                "summary"
            ]

        try:
            search = chat(f"搜索 {resource['name']}")
            assert search["action"] == "search"
            assert [item["id"] for item in search["result"]["items"]] == [
                resource["id"]
            ]
            assert resource["location"] in search["reply"]
            start = (
                datetime.now(ZoneInfo("Asia/Shanghai")) + timedelta(days=2)
            ).replace(hour=23, minute=30, second=0, microsecond=0)
            end = start + timedelta(hours=1)
            ws_url = (
                base_url.replace("http://", "ws://").replace("https://", "wss://")
                + "/api/ws"
            )
            with connect(ws_url, origin=origin, open_timeout=10) as socket:
                socket.send(json.dumps({"token": admin["access_token"]}))
                assert json.loads(socket.recv(timeout=10))["type"] == "connected"
                before = summary()
                result = chat(
                    f"预约资源#{resource['id']} {start.isoformat()} 至 {end.isoformat()}"
                )
                assert result["action"] == "book"
                booking = result["result"]
                assert datetime.fromisoformat(booking["start_at"]) == start
                assert datetime.fromisoformat(booking["end_at"]) == end
                first_event = changed(socket)
                after_booking = summary()
                assert after_booking["total_bookings"] == before["total_bookings"] + 1
                assert (
                    after_booking["confirmed_bookings"]
                    == before["confirmed_bookings"] + 1
                )
                assert after_booking["booked_hours"] == before["booked_hours"] + 1
                listing = chat("查看我的预约")
                assert len(listing["result"]) == 1
                assert listing["result"][0]["location"] == resource["location"]
                for text in [resource["name"], resource["location"], "已确认"]:
                    assert text in listing["reply"]
                for instant in [start, end]:
                    assert instant.strftime("%Y-%m-%d %H:%M") in listing["reply"]
                cancelled = chat(f"取消预约#{booking['id']}")
                assert cancelled["result"]["status"] == "cancelled"
                booking = None
                second_event = changed(socket)
                after_cancel = summary()
                assert after_cancel["total_bookings"] == after_booking["total_bookings"]
                assert (
                    after_cancel["confirmed_bookings"] == before["confirmed_bookings"]
                )
                assert (
                    after_cancel["cancelled_bookings"]
                    == before["cancelled_bookings"] + 1
                )
                assert after_cancel["booked_hours"] == before["booked_hours"]
                evidence.update(
                    passed=True,
                    summary={
                        "before": before,
                        "booked": after_booking,
                        "cancelled": after_cancel,
                    },
                    admin_events=[first_event, second_event],
                    agent_search={
                        "action": search["action"],
                        "resource_id": resource["id"],
                    },
                    agent_booking_details=listing["reply"],
                    booking_interval={
                        "start": start.isoformat(),
                        "end": end.isoformat(),
                    },
                )
        finally:
            if booking:
                checked(
                    client.post(
                        f"/api/bookings/{booking['id']}/cancel",
                        headers=student_headers,
                        json={},
                    )
                )
            checked(
                client.post(
                    f"/api/resources/{resource['id']}/archive",
                    headers=admin_headers,
                    json={"version": resource["version"]},
                )
            )
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:58080")
    parser.add_argument("--origin", default="http://localhost:58080")
    parser.add_argument(
        "--output", type=Path, default=Path("artifacts/bug-review/deployed-check.json")
    )
    args = parser.parse_args()
    evidence = run(args.base_url, args.origin)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(evidence, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

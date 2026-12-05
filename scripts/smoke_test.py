"""Verify deployed HTTP, WebSocket and Celery services using isolated demo fixtures."""

import argparse
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx
from celery import Celery
from websockets.sync.client import connect


def run(base_url: str, redis_url: str, origin: str) -> dict:
    evidence = {
        "base_url": base_url,
        "executed_at": datetime.now(UTC).isoformat(),
        "checks": [],
    }

    def check(response, status):
        if response.status_code != status:
            raise RuntimeError(
                f"{response.request.url.path}: {response.status_code} {response.text}"
            )
        return response.json()

    with httpx.Client(base_url=base_url, timeout=15) as client:
        student = check(
            client.post(
                "/api/auth/login",
                json={"email": "student@campus.edu", "password": "Student123!"},
            ),
            200,
        )
        admin = check(
            client.post(
                "/api/auth/login",
                json={"email": "admin@campus.edu", "password": "Admin123!"},
            ),
            200,
        )
        alice = {"Authorization": "Bearer " + student["access_token"]}
        bob = {"Authorization": "Bearer " + admin["access_token"]}
        resource = check(
            client.post(
                "/api/resources",
                headers=bob,
                json={
                    "name": "集成验收 " + uuid4().hex[:8],
                    "kind": "equipment",
                    "location": "验收实验室",
                    "capacity": 1,
                    "description": "独立验收资源，结束后归档",
                },
            ),
            201,
        )
        start = (datetime.now(UTC) + timedelta(days=4)).replace(
            minute=0, second=0, microsecond=0
        )
        slot = {
            "resource_id": resource["id"],
            "start_at": start.isoformat(),
            "end_at": (start + timedelta(hours=1)).isoformat(),
        }
        ws_url = (
            base_url.replace("http://", "ws://").replace("https://", "wss://")
            + "/api/ws"
        )
        booking = promoted = None
        try:
            with connect(ws_url, origin=origin, open_timeout=10) as socket:
                socket.send(json.dumps({"token": student["access_token"]}))
                assert json.loads(socket.recv(timeout=10))["type"] == "connected"
                booking = check(
                    client.post(
                        "/api/bookings",
                        headers=alice,
                        json={**slot, "idempotency_key": str(uuid4())},
                    ),
                    201,
                )
                event = json.loads(socket.recv(timeout=10))
                assert event["notification"]["kind"] == "booking_confirmed"
                evidence["checks"].append("WebSocket 收到已持久化的预约确认通知")
            check(
                client.post(
                    "/api/bookings",
                    headers=bob,
                    json={**slot, "idempotency_key": str(uuid4())},
                ),
                409,
            )
            waiter = check(client.post("/api/waitlist", headers=bob, json=slot), 201)
            cancelled = check(
                client.post(
                    f"/api/bookings/{booking['id']}/cancel",
                    headers=alice,
                    json={"version": booking["version"]},
                ),
                200,
            )
            booking = None
            assert len(cancelled["promoted_booking_ids"]) == 1
            queue = check(client.get("/api/waitlist", headers=bob), 200)
            item = next(item for item in queue if item["id"] == waiter["id"])
            assert item["status"] == "promoted"
            promoted_id = item["booking_id"]
            promoted = next(
                b
                for b in check(client.get("/api/bookings", headers=bob), 200)
                if b["id"] == promoted_id
            )
            evidence["checks"].append("预约→冲突409→候补→取消→候补晋升")
            moved = check(
                client.patch(
                    f"/api/bookings/{promoted['id']}",
                    headers=bob,
                    json={
                        "version": promoted["version"],
                        "start_at": (start + timedelta(days=1)).isoformat(),
                        "end_at": (start + timedelta(days=1, hours=1)).isoformat(),
                    },
                ),
                200,
            )
            promoted = moved
            check(
                client.post(
                    f"/api/bookings/{promoted['id']}/cancel",
                    headers=bob,
                    json={"version": promoted["version"]},
                ),
                200,
            )
            promoted = None
            evidence["checks"].append("已晋升预约可按正常版本规则改期和取消")
            agent = check(
                client.post(
                    "/api/agent/chat",
                    headers=alice,
                    json={"message": "搜索设备", "request_id": str(uuid4())},
                ),
                200,
            )
            assert agent["mode"] == "demo" and agent["result"]["total"] > 0
            analytics = check(client.get("/api/analytics?days=30", headers=bob), 200)
            assert len(analytics["daily"]) == 30
            evidence["checks"].append("Agent LangGraph 搜索及真实运营统计")
            celery = Celery("smoke", broker=redis_url, backend=redis_url)
            evidence["jobs"] = {}
            for task in [
                "dispatch_notifications",
                "send_reminders",
                "expire_bookings",
                "compute_daily_stats",
            ]:
                result = celery.send_task(f"campushub.{task}").get(timeout=35)
                evidence["jobs"][task] = result
            evidence["checks"].append(
                "四类任务经真实 Redis broker 投递至 Celery worker 并返回结果"
            )
            evidence["passed"] = True
        finally:
            for entity, headers in [(booking, alice), (promoted, bob)]:
                if entity:
                    client.post(
                        f"/api/bookings/{entity['id']}/cancel", headers=headers, json={}
                    )
            check(
                client.post(
                    f"/api/resources/{resource['id']}/archive",
                    headers=bob,
                    json={"version": resource["version"]},
                ),
                200,
            )
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:58000")
    parser.add_argument("--redis-url", default="redis://127.0.0.1:56379/0")
    parser.add_argument("--origin", default="http://localhost:58080")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parents[1] / "artifacts/smoke.json",
    )
    args = parser.parse_args()
    result = run(args.base_url.rstrip("/"), args.redis_url, args.origin)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

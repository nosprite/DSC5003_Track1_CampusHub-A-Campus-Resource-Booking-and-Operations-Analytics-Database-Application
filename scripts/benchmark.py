"""Measure real HTTP/PostgreSQL/Redis behavior in a disposable demo environment."""

from __future__ import annotations

import argparse
import json
import math
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import httpx

ROOT = Path(__file__).resolve().parents[1]


def percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    position = (len(ordered) - 1) * percent / 100
    low, high = math.floor(position), math.ceil(position)
    return round(ordered[low] + (ordered[high] - ordered[low]) * (position - low), 3)


def measurements(values: list[float], elapsed: float | None = None) -> dict:
    return {
        "requests": len(values),
        "mean_ms": round(statistics.mean(values), 3),
        "p50_ms": percentile(values, 50),
        "p95_ms": percentile(values, 95),
        "max_ms": round(max(values), 3),
        "throughput_rps": round(len(values) / elapsed, 3) if elapsed else None,
    }


def expect(response: httpx.Response, *statuses: int):
    if response.status_code not in statuses:
        raise RuntimeError(
            f"{response.request.method} {response.request.url.path}: "
            f"expected {statuses}, got {response.status_code}: {response.text[:600]}"
        )
    return response.json() if response.content else {}


def login(client, email, password):
    body = expect(
        client.post("/api/auth/login", json={"email": email, "password": password}), 200
    )
    return {"Authorization": f"Bearer {body['access_token']}"}


def delta(before, after):
    hits = int(after.get("hits", 0)) - int(before.get("hits", 0))
    misses = int(after.get("misses", 0)) - int(before.get("misses", 0))
    return {
        "hits": hits,
        "misses": misses,
        "hit_rate": round(hits / (hits + misses), 5) if hits + misses else 0,
    }


def run(args):
    result = {
        "started_at": datetime.now(UTC).isoformat(),
        "base_url": args.base_url,
        "concurrency": args.concurrency,
        "environment": "live HTTP API, PostgreSQL and Redis",
        "limitations": [
            "使用合成数据和本机硬件，结果不代表生产容量保证。",
            "缓存指标为全局计数差值，其他并发流量可能影响结果。",
            "冷缓存样本通过资源更新使缓存失效，仅计时随后的GET请求。",
            "并发预约延迟包括HTTP连接建立成本。",
        ],
    }
    resource, winner = None, None
    with httpx.Client(base_url=args.base_url, timeout=30) as client:
        result["health"] = expect(client.get("/api/health"), 200)
        admin = login(client, args.admin_email, args.admin_password)
        student = login(client, args.student_email, args.student_password)
        run_id = uuid4().hex[:10]
        resource = expect(
            client.post(
                "/api/resources",
                headers=admin,
                json={
                    "name": f"Benchmark {run_id}",
                    "kind": "meeting_room",
                    "location": "Test laboratory",
                    "capacity": 8,
                    "description": "Isolated benchmark fixture",
                },
            ),
            200,
            201,
        )
        try:
            start = (datetime.now(UTC) + timedelta(days=2)).replace(
                minute=0, second=0, microsecond=0
            )
            payload = {
                "resource_id": resource["id"],
                "start_at": start.isoformat(),
                "end_at": (start + timedelta(hours=1)).isoformat(),
            }

            def reserve(index):
                started = time.perf_counter()
                response = httpx.post(
                    f"{args.base_url.rstrip('/')}/api/bookings",
                    headers=student,
                    json=dict(payload, idempotency_key=f"benchmark-{run_id}-{index}"),
                    timeout=30,
                )
                return (
                    response.status_code,
                    (time.perf_counter() - started) * 1000,
                    response.json(),
                )

            started = time.perf_counter()
            with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
                rows = list(pool.map(reserve, range(args.concurrency)))
            elapsed = time.perf_counter() - started
            successes = [body for code, _, body in rows if code in (200, 201)]
            winner = successes[0] if successes else None
            ok = len(successes) == 1 and all(
                code in (200, 201, 409) for code, _, _ in rows
            )
            result["reservation_conflict"] = {
                **measurements([latency for _, latency, _ in rows], elapsed),
                "statuses": dict(Counter(str(code) for code, _, _ in rows)),
                "confirmed_count": len(successes),
                "passed": ok,
                "expected": "exactly one success, every competitor returns 409",
            }
            params = {"q": f"Benchmark {run_id}", "page": 1, "page_size": 20}

            def metrics():
                return expect(
                    client.get("/api/admin/cache-metrics", headers=admin), 200
                )

            def query():
                began = time.perf_counter()
                expect(
                    client.get("/api/resources", headers=student, params=params), 200
                )
                return (time.perf_counter() - began) * 1000

            before = metrics()
            cold = []
            for index in range(args.cold_requests):
                resource = expect(
                    client.patch(
                        f"/api/resources/{resource['id']}",
                        headers=admin,
                        json={
                            "description": f"Cache invalidation {run_id} #{index}",
                            "version": resource["version"],
                        },
                    ),
                    200,
                )
                cold.append(query())
            after_cold = metrics()
            query()
            before_warm = metrics()
            started = time.perf_counter()
            warm = [query() for _ in range(args.requests)]
            warm_elapsed = time.perf_counter() - started
            after_warm = metrics()
            warm_cache = delta(before_warm, after_warm)
            result["resources_query"] = {
                "cold": {**measurements(cold), "cache": delta(before, after_cold)},
                "warm": {**measurements(warm, warm_elapsed), "cache": warm_cache},
                "mean_speedup": round(statistics.mean(cold) / statistics.mean(warm), 3),
                "cache_effect_verified": warm_cache["hit_rate"] >= 0.9,
            }
            result["passed"] = ok and result["resources_query"]["cache_effect_verified"]
        finally:
            cleanup = []
            if winner:
                response = client.post(
                    f"/api/bookings/{winner['id']}/cancel",
                    headers=student,
                    json={"version": winner["version"]},
                )
                cleanup.append(
                    {
                        "operation": "cancel_fixture_booking",
                        "status": response.status_code,
                    }
                )
            if resource:
                response = client.patch(
                    f"/api/resources/{resource['id']}",
                    headers=admin,
                    json={"status": "archived", "version": resource["version"]},
                )
                cleanup.append(
                    {
                        "operation": "archive_fixture_resource",
                        "status": response.status_code,
                    }
                )
            result["cleanup"] = cleanup
    result["finished_at"] = datetime.now(UTC).isoformat()
    return result


def report(data):
    conflict, query = data["reservation_conflict"], data["resources_query"]
    cold, warm = query["cold"], query["warm"]
    rows = [
        "# 数据库与 API 性能评估报告",
        "",
        f"执行时间 UTC：{data['started_at']}",
        "",
        f"整体核验：**{'通过' if data['passed'] else '未通过'}**；原始数据见 `artifacts/performance.json`。",
        "",
        "## 预约冲突事务正确性",
        "",
        f"同资源同时段 {data['concurrency']} 个并发请求、不同幂等键；成功数 {conflict['confirmed_count']}。",
        f"HTTP 状态分布：`{json.dumps(conflict['statuses'])}`；要求恰好一个成功，其余全部 409。",
        "",
        "## 资源检索与 Redis 缓存",
        "",
        "| 场景 | 请求数 | 平均 ms | p50 ms | p95 ms | 命中率 |",
        "|---|---:|---:|---:|---:|---:|",
        f"| 冷缓存 | {cold['requests']} | {cold['mean_ms']} | {cold['p50_ms']} | {cold['p95_ms']} | {cold['cache']['hit_rate']:.1%} |",
        f"| 暖缓存 | {warm['requests']} | {warm['mean_ms']} | {warm['p50_ms']} | {warm['p95_ms']} | {warm['cache']['hit_rate']:.1%} |",
        "",
        f"暖缓存串行吞吐量 {warm['throughput_rps']} 请求/秒；冷/暖平均延迟比 {query['mean_speedup']}。",
        "该吞吐量是单线程重复请求实测结果，不能等同于系统极限容量。",
        "",
        "## 方法与限制",
        "",
    ]
    rows += [f"- {item}" for item in data["limitations"]]
    rows += [
        "",
        f"运行后清理：`{json.dumps(data['cleanup'])}`。",
        "",
        f"复现：`.venv/bin/python scripts/benchmark.py --base-url {data['base_url']}`。",
        "",
    ]
    return "\n".join(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--requests", type=int, default=100)
    parser.add_argument("--cold-requests", type=int, default=10)
    parser.add_argument("--admin-email", default="admin@campus.edu")
    parser.add_argument("--admin-password", default="Admin123!")
    parser.add_argument("--student-email", default="student@campus.edu")
    parser.add_argument("--student-password", default="Student123!")
    parser.add_argument(
        "--output", type=Path, default=ROOT / "artifacts/performance.json"
    )
    parser.add_argument(
        "--report", type=Path, default=ROOT / "docs/performance-report.md"
    )
    args = parser.parse_args()
    if args.concurrency < 2 or args.requests < 1 or args.cold_requests < 1:
        parser.error("concurrency >= 2 and request counts >= 1 required")
    try:
        data = run(args)
    except Exception as exc:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps({"passed": False, "error": str(exc)}, indent=2) + "\n"
        )
        raise
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    args.report.write_text(report(data))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    if not data["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()

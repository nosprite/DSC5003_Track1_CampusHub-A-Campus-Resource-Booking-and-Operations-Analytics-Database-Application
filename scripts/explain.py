"""Record actual PostgreSQL EXPLAIN ANALYZE plans without disabling the planner."""

from __future__ import annotations

import argparse
import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, text

ROOT = Path(__file__).resolve().parents[1]


def nodes(plan: dict) -> list[str]:
    label = plan["Node Type"]
    if plan.get("Index Name"):
        label += " [" + plan["Index Name"] + "]"
    return [label] + [item for child in plan.get("Plans", []) for item in nodes(child)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database-url", default=os.getenv("DATABASE_URL"))
    args = parser.parse_args()
    if not args.database_url:
        parser.error("Set DATABASE_URL or pass --database-url")
    now = datetime.now(UTC)
    queries = {
        "resource_type_page": (
            "SELECT id,name,kind,location,capacity FROM resources WHERE status='active' AND kind='study_room' ORDER BY id LIMIT 20",
            {},
        ),
        "resource_keyword": (
            "SELECT id,name FROM resources WHERE status='active' AND (name || ' ' || location || ' ' || description) ILIKE :term LIMIT 20",
            {"term": "%图书%"},
        ),
        "user_booking_history": (
            "SELECT id,resource_id,start_at,end_at,status FROM bookings WHERE user_id=:uid ORDER BY start_at DESC LIMIT 20",
            {"uid": 2},
        ),
        "resource_active_overlap": (
            "SELECT id,start_at,end_at FROM bookings WHERE resource_id=:rid AND status='confirmed' AND tstzrange(start_at,end_at,'[)') && tstzrange(CAST(:begin AS timestamptz),CAST(:end AS timestamptz),'[)')",
            {"rid": 1, "begin": now, "end": now + timedelta(days=3)},
        ),
        "daily_aggregate": (
            "SELECT date(start_at AT TIME ZONE 'UTC') AS day, count(*) FILTER (WHERE status<>'cancelled') AS bookings FROM bookings WHERE start_at>=:begin GROUP BY day ORDER BY day",
            {"begin": now - timedelta(days=30)},
        ),
        "notification_outbox": (
            "SELECT id,user_id,message FROM notifications WHERE delivered_at IS NULL ORDER BY id LIMIT 100",
            {},
        ),
    }
    output = {
        "executed_at": now.isoformat(),
        "plans": {},
        "note": "Actual PostgreSQL planner; no enable_seqscan override; timings are one local sample.",
    }
    engine = create_engine(args.database_url)
    with engine.begin() as connection:
        connection.execute(text("ANALYZE users, resources, bookings, notifications"))
        output["postgresql"] = connection.scalar(text("SELECT version()"))
        output["row_counts"] = {
            table: connection.scalar(text(f"SELECT count(*) FROM {table}"))
            for table in ["users", "resources", "bookings", "waitlist", "notifications"]
        }
        output["indexes"] = [
            dict(row._mapping)
            for row in connection.execute(
                text(
                    "SELECT tablename,indexname,indexdef FROM pg_indexes WHERE schemaname='public' ORDER BY tablename,indexname"
                )
            )
        ]
        for name, (sql, params) in queries.items():
            value = connection.execute(
                text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + sql), params
            ).scalar()[0]
            output["plans"][name] = {
                "sql": sql,
                "plan": value,
                "nodes": nodes(value["Plan"]),
            }
    (ROOT / "artifacts/query-plans.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    )
    lines = [
        "# PostgreSQL 查询计划实测",
        "",
        f"执行时间 UTC：{output['executed_at']}",
        "",
        f"数据库规模：`{json.dumps(output['row_counts'])}`。",
        "",
        "执行真实 EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)，不禁用顺序扫描，不强制索引。原始计划和索引定义见 `artifacts/query-plans.json`。",
        "",
        "| 查询 | 执行 ms | 返回行数 | 实际计划节点 |",
        "|---|---:|---:|---|",
    ]
    for name, value in output["plans"].items():
        plan = value["plan"]
        lines.append(
            f"| {name} | {plan['Execution Time']} | {plan['Plan']['Actual Rows']} | {' → '.join(value['nodes'])} |"
        )
    lines += [
        "",
        "资源表很小时，优化器选择顺序扫描可能比索引更便宜，不能据此认定索引失效。预约按用户和时间的查询、active时间范围冲突检查应结合上表实际节点判断索引使用。日聚合读取大量记录时顺序扫描/哈希聚合是合理候选。",
        "",
        "这些是单次本机采样，数据页和操作系统缓存已经预热；执行时间不能替代HTTP压测。生产数据量增长后需重新ANALYZE并以真实条件复测。",
        "",
        "复现：`DATABASE_URL=... .venv/bin/python scripts/explain.py`。",
        "",
    ]
    (ROOT / "docs/query-plan-report.md").write_text("\n".join(lines))
    print(
        json.dumps(
            {
                "row_counts": output["row_counts"],
                "plans": {
                    name: {
                        "nodes": item["nodes"],
                        "execution_ms": item["plan"]["Execution Time"],
                    }
                    for name, item in output["plans"].items()
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()

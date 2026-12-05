# PostgreSQL 查询计划实测

执行时间 UTC：2026-11-14T03:09:11.210058+00:00

数据库规模：`{"users": 151, "resources": 51, "bookings": 8362, "waitlist": 1, "notifications": 12}`。

执行真实 EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON)，不禁用顺序扫描，不强制索引。原始计划和索引定义见 `artifacts/query-plans.json`。

| 查询 | 执行 ms | 返回行数 | 实际计划节点 |
|---|---:|---:|---|
| resource_type_page | 0.019 | 15 | Limit → Sort → Seq Scan |
| resource_keyword | 0.033 | 15 | Limit → Seq Scan |
| user_booking_history | 0.03 | 20 | Limit → Index Scan [ix_booking_user_time] |
| resource_active_overlap | 0.139 | 2 | Index Scan [ex_booking_overlap] |
| daily_aggregate | 1.154 | 34 | Sort → Aggregate → Seq Scan |
| notification_outbox | 0.012 | 8 | Limit → Sort → Seq Scan |

资源表很小时，优化器选择顺序扫描可能比索引更便宜，不能据此认定索引失效。预约按用户和时间的查询、active时间范围冲突检查应结合上表实际节点判断索引使用。日聚合读取大量记录时顺序扫描/哈希聚合是合理候选。

这些是单次本机采样，数据页和操作系统缓存已经预热；执行时间不能替代HTTP压测。生产数据量增长后需重新ANALYZE并以真实条件复测。

复现：`DATABASE_URL=... .venv/bin/python scripts/explain.py`。

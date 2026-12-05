# 需求覆盖与验收矩阵

| 需求 | 实现位置 | 验收方式 |
|---|---|---|
| 自习室/会议室/共享设备生命周期 | models.Resource、services、React资源页 | 提交、检索、维护、归档；有未来预约时拒绝停用 |
| 用户与访问控制 | auth、schemas、API依赖 | 注册、登录、失效token、跨用户操作403/404、管理员统计 |
| 预约/取消/改期 | services预约事务 | 正常提交、冲突409、过期version、幂等重试、不丢原时段 |
| 高并发事务原子性 | 资源行锁、GiST排斥约束 | 测试并发抢占；benchmark同slot20请求恰好一胜 |
| 候补队列 | Waitlist、取消/改期事务 | FIFO晋升、重复拒绝、撤回、过期处理、多个不重叠候补 |
| 持久通知与实时推送 | Notification outbox、tasks、/ws | WebSocket鉴权、消息去重、断线HTTP补取、重试 |
| Celery异步通知/提醒/统计 | tasks.celery_app、beat | 任务执行、重复运行幂等、异常重试、记录更新 |
| 运营分析/ECharts | services.analytics、React统计页 | 真实数据库聚合、按日/类型/热门/小时、管理员可见 |
| PostgreSQL+SQLAlchemy | models、db、migrate | PostgreSQL建表、约束负例、外键、exclusion |
| Redis缓存/临时状态/分布式锁 | cache、services | 锁token归属、TTL、失效、断连回退、命中率实测 |
| LangChain+LangGraph Agent | agent、agent_routes | 搜索/预约查询/提交/改期/取消、共用服务校验、模式标识 |
| Agent审计与异常补偿 | AuditLog、Agent rollback | before/after/trace、request_id幂等、版本冲突、无权拒绝 |
| 合成数据 | app.seed | 固定随机种子、三类资源、热度/周末分布、非重叠历史 |
| 单元与集成测试 | backend/tests、frontend测试 | pytest、Vitest、coverage报告；真实PG/Redis集成 |
| 端到端业务流 | API集成用例及前端交互 | 预约→冲突→候补→取消→晋升→通知；并发和WS |
| 性能评估 | scripts/benchmark.py | HTTP延迟p50/p95、吞吐、同slot冲突、冷暖命中率 |
| 容器化 | compose.yaml、Dockerfile、nginx | config、服务健康、API及Web可访问 |
| GitHub Actions | .github/workflows/ci.yml | lint、覆盖率>=80%、前端测试/构建、image build |
| 文档 | docs及README | 数据库/API/部署/测试/性能证据可复现 |

本矩阵描述功能与验收入口；是否通过以 `docs/test-report.md`、`docs/performance-report.md` 和原始运行记录为准，不以文件存在代替执行验证。

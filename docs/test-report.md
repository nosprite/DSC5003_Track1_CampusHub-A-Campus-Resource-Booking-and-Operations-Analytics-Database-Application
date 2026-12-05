# 功能验证与测试报告

最新回归日期：2026-11-18（Asia/Shanghai）。本次 A-D 修复明细与部署证据见 [BUG 修复报告](bug-fix-report.md)。下表的功能验证已更新至修复版；性能基准和查询计划为 2026-11-14 的历史记录，本次未重新测量。

## 环境与隔离

macOS Apple Silicon；Python 3.12；Node.js 24；真实 PostgreSQL 17 / Redis 7。测试使用专用 `campushub_test` 数据库与 Redis db15；演示服务使用 `campushub` 与 Redis db0。后端测试直接验证 PostgreSQL 约束和事务，未用 SQLite 替代。

## 已完成的自动化验证

| 检查 | 实测结果 | 证据 |
|---|---|---|
| 后端 pytest | 45 passed，11.93 秒；无失败/跳过 | artifacts/pytest.log、pytest.xml |
| 后端行覆盖率 | 95.11%，达到 CI 80%门禁 | artifacts/coverage.json、coverage.xml |
| Python规范检查 | backend/app、backend/tests、scripts 的 Ruff check 与 format --check 通过 | 本机命令校验；CI同命令 |
| 前端组件/交互测试 | 23 tests 通过；覆盖Agent卡片、时段弹窗、详情、快捷按钮及统计同步 | artifacts/frontend-test.log、vitest.xml（最终运行记录） |
| 前端类型/格式/生产构建 | lint、format:check、build 通过 | artifacts/frontend-check.log |
| Compose配置 | docker compose config --quiet 通过 | 本地执行 |
| Docker API镜像 | 2026-11-18修复版构建及健康检查通过 | artifacts/bug-review/docker-build-final.log |
| Docker前端镜像与同源代理 | 修复版构建通过；同源health、HTTP与WebSocket smoke通过 | artifacts/bug-review/docker-build-final.log、smoke-web.json |
| 生产镜像依赖 | pip check：No broken requirements found | artifacts/docker-build-release-retry.log |
| 20并发预约冲突 | 1×201、19×409；恰好一个确认预约 | artifacts/performance.json |
| Redis缓存 | 暖缓存100请求，100命中；p95 5.105ms | docs/performance-report.md |
| PostgreSQL查询计划 | 用户历史/冲突查询实际命中对应索引 | docs/query-plan-report.md |

## 场景覆盖

认证注册登录、token校验、角色与跨用户权限；三类资源提交、检索、缓存、维护与归档；预约幂等与相邻时段、非法时间、并发冲突、直接数据库约束负例、改期冲突保留原时段；候补FIFO晋升、撤回、通知归属和已读；WebSocket鉴权和实时推送；Redis断连回源与预约正确性；通知outbox重复运行、提醒、预约到期、每日统计重算及迁日旧快照清理；合成种子重复运行；Agent解析、查询、提交、预约、改期、取消、候补、操作审计、请求幂等、补偿与过期版本拒绝。

前端测试覆盖登录错误、资源检索、预约冲突→候补、取消预约，以及Agent异步滚动不泄漏Promise的StrictMode回归。浏览器实测过程中发现Agent effect返回Promise导致页面异常，修复后重新构建并增加回归测试。

2026-11-18 新增回归覆盖未来预约/取消的订单指标、历史使用口径、候补改期、Redis离线管理员WebSocket、Agent详细结果与跨日ISO时间；前端覆盖资源卡片→弹窗→Agent预约/候补、持续快捷入口、业务拒绝及网络失败幂等、提交期间输入/关闭锁定、统计范围失败保持旧口径、15秒轮询/返回前台、管理员与学生事件隔离。浏览器实际确认学生新增预约与取消后管理员页面自动更新，无需手动刷新。

## 独立运行集成与边界

Compose 六服务已启动：api、frontend、postgres、redis、worker 的健康检查均为 healthy，beat 为 running。迁移正常退出，API健康检查确认 PostgreSQL 与Redis可用，Celery inspect ping返回pong。记录见 `artifacts/compose-startup-final.log` 和 `compose-status.json`。

初版独立 smoke 在容器 API `http://127.0.0.1:58000` 上通过，记录保留在 `artifacts/smoke.json`。2026-11-18 修复版在前端同源入口再次通过预约→冲突409→候补→取消→晋升、晋升后改期/取消、WebSocket持久通知、LangGraph检索及运营统计。四类任务由真实Redis broker投递并返回：outbox发布5条、提醒/到期扫描正常返回、每日统计重算2720行。记录见 `artifacts/bug-review/smoke-web.json`；提醒和到期的非空业务转换由pytest覆盖，不能把本次返回0条解释为实际发生了提醒或过期转换。

最终通过前端 Nginx `http://127.0.0.1:58080` 同源入口重复执行完整 smoke（包括WebSocket与四类真实broker任务），全部通过，证据为 `artifacts/smoke-web.json`。同源 `/api/health` 确认 database=true、redis=true；浏览器管理员登录、运营页面和通知连接正常。Nginx使用Docker内置DNS动态解析API，避免API容器重建后沿用旧IP。性能数字来自本机合成数据，只能作为当前开发环境基准。

LangChain模型结构化适配使用stub进行了自动化验证；未配置提供方密钥，因此未执行外部LLM请求。默认demo模式有明确中文指令范围，不能解释为开放式语言理解能力已由真实模型验收。

GitHub Actions工作流已配置，且本机执行了对应lint、测试、覆盖率和构建；未推送远程仓库，因此没有声称GitHub托管运行已通过。

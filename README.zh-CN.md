# CampusHub · 校园共享资源预约与运营分析平台

CampusHub 是一个面向高校的共享资源预约系统，覆盖**自习室、会议室、共享设备**的检索、预约、候补、通知与运营分析。项目定位为 **Track 1 · Database Application Development**，重点展示 PostgreSQL 约束与事务、Redis 缓存与分布式锁、Celery 异步任务，以及可审计、可补偿的 LangGraph Agent。

技术栈：React 19 + TypeScript + ECharts / FastAPI / PostgreSQL 17 / SQLAlchemy 2 / Redis 7 / Celery / LangChain + LangGraph。

## 快速开始

Docker 路径适用于 macOS、Linux 与 Windows。Python 与 Node 仅用于本地开发和测试。以下命令均在项目根目录执行。

### macOS / Linux / WSL2

```bash
cp .env.example .env

# 生成签名密钥，把输出填到 .env 的 JWT_SECRET 行：
openssl rand -hex 32

make demo        # 或执行下方的两条 docker compose 命令
```

### Windows（PowerShell）

```powershell
Copy-Item .env.example .env

# 生成签名密钥，把输出填到 .env 的 JWT_SECRET 行：
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
($bytes | ForEach-Object { $_.ToString("x2") }) -join ""

docker compose up --build -d
docker compose --profile demo run --rm seed
```

macOS/Linux 没有 `make` 时，执行 Windows 代码块中的两条 `docker compose` 命令即可。

打开 `http://localhost:8080`，使用 `student@campus.edu` / `Student123!` 登录。首次运行会下载基础镜像、Python wheel 与 npm 包，视网络可能需要数分钟到数十分钟。停止服务用 `docker compose down`。端口被占用见 7.2；本地开发与测试见第 8、9 节。

---

## 1. 项目简介

校园中的自习室、会议室与投影设备通常通过线下登记或分散表格管理，容易出现时段冲突、资源闲置与信息不透明。CampusHub 把「资源 → 时段 → 预约 → 候补 → 通知 → 统计」收敛到一套系统中：

- **资源独占预约**：一个资源在同一时间段只允许一条已确认预约，`capacity` 只表示房间人数或设备数量，不做同房间按座位并行预约。
- **数据库保证正确性**：PostgreSQL `btree_gist` 排斥约束禁止时间区间重叠，即使 Redis 故障或绕过服务层写入也无法产生冲突。
- **候补自动流转**：预约冲突可加入 FIFO 候补；取消或改期释放时段时，同一事务内自动晋升满足条件的候补。
- **运营可观测**：管理员可查看按日、资源类型、热门资源与小时的聚合数据，并通过 WebSocket 收到变更提示。
- **智能助手**：支持中文指令完成搜索、预约、改期、取消、候补、资源提交与通知查询；所有写操作复用同一业务服务层，并保留审计与可校验的补偿能力。

---

## 2. 主要功能

### 2.1 普通用户（student）

| 功能 | 说明 |
|---|---|
| 注册 / 登录 | 注册仅创建 `student` 角色；JWT Bearer 认证，token 存于浏览器 `sessionStorage` |
| 资源检索 | 关键词搜索（名称 / 位置 / 描述）、按类型筛选（自习室 / 会议室 / 设备）、分页（默认 9 条/页） |
| 资源提交 | 任何登录用户可提交共享资源，提交者成为 `owner` |
| 预约 | 必须携带时区，开始时间在未来 90 天内，单次最长 8 小时；带幂等键防重复提交 |
| 冲突处理 | 时段被占用返回 `409`，界面保留输入并提供「加入候补」入口 |
| 改期 / 取消 | 仅未开始的有效预约可改期或取消；使用 `version` 乐观锁防止旧页面覆盖 |
| 候补 | 加入被占用时段的 FIFO 队列；可撤回；晋升后自动生成预约与通知 |
| 通知中心 | 持久化通知 + WebSocket 实时推送；未连接时 30 秒轮询兜底 |
| 智能助手 | 自然语言查询与写操作，展示可点击的资源卡片与完整预约详情 |

### 2.2 管理员（admin）

| 功能 | 说明 |
|---|---|
| 资源维护 | `PATCH /resources/{id}` 修改资源；存在未结束预约时拒绝设为 `maintenance` / `archived` |
| 资源归档 | 管理员可在界面归档任意资源；资源提交者可通过 `POST /resources/{id}/archive` 归档自己提交的资源（界面上的归档按钮仅对管理员显示） |
| 运营分析 | 7 / 30 / 90 天范围；订单摘要、每日趋势、类型分布、热门资源 TOP 10、24 小时热度 |
| 实时更新 | 学生新增/取消预约后，管理员页面通过 `analytics_changed` 事件自动刷新（另有 15 秒轮询与返回前台校验） |
| 缓存指标 | `GET /api/admin/cache-metrics` 查看 Redis 命中数、未命中数、命中率与缓存代数 |

### 2.3 平台能力

- **Agent 意图**：`search` / `bookings` / `book` / `reschedule` / `cancel` / `waitlist` / `submit` / `notifications` / `help`。
- **两种解析模式**：`AGENT_MODE=demo` 为无需密钥的中文指令解析；`AGENT_MODE=llm` 使用 OpenAI 结构化输出。
- **操作审计**：`audit_logs` 记录意图、执行前后快照、实体 ID、版本、错误与图节点轨迹。
- **条件补偿**：新预约→取消、改期→恢复旧时段、资源提交→归档、新候补→撤回；取消预约不提供自动逆转。
- **异步任务**：通知 outbox 发布、到期提醒、结束预约、每日统计重算。
- **健康检查**：`GET /api/health` 同时报告 PostgreSQL 与 Redis 状态。

---

## 3. 技术栈与外部依赖

### 3.1 后端

| 依赖 | 版本（`requirements.lock`） | 用途 |
|---|---|---|
| Python | `>=3.12`（`pyproject.toml`） | 运行时 |
| FastAPI | 0.162.7 | REST + WebSocket 框架 |
| Uvicorn | 0.54.0 | ASGI 服务器 |
| SQLAlchemy | 2.0.57 | ORM、事务、约束声明 |
| psycopg | 3.3.9 | PostgreSQL 驱动 |
| Pydantic / pydantic-settings | 2.14.3 / 2.16.3 | 请求校验与配置 |
| Redis（客户端） | 6.4.0 | 缓存、租约锁、Celery broker/backend |
| Celery | 5.7.0 | 异步任务与定时调度 |
| PyJWT | 2.15.1 | HS256 token |
| LangChain | 1.5.0 | `StructuredTool` 工具封装 |
| langchain-openai | 1.8.0 | LLM 模式结构化输出 |
| LangGraph | 1.2.22 | `plan → execute → format` 状态图 |
| httpx | 0.28.1 | 测试客户端与脚本 HTTP 调用 |

### 3.2 前端

| 依赖 | 版本（`package.json`） | 用途 |
|---|---|---|
| React / React DOM | ^19.2.0 | UI |
| TypeScript | ^5.9.0 | 类型检查（`strict`） |
| ECharts | ^6.0.0 | 运营分析图表（按需引入 + 懒加载） |
| lucide-react | ^0.468.0 | 图标 |
| Vite | ^7.2.0 | 开发服务器与生产构建 |
| Vitest | ^4.0.0 | 单元/组件测试 |
| Testing Library | ^16.3.0（React） | 交互测试 |
| jsdom | ^27.0.0 | 测试 DOM 环境 |
| Prettier | ^3.10.1 | 格式检查 |

### 3.3 基础设施

| 组件 | 版本 / 镜像 | 说明 |
|---|---|---|
| PostgreSQL | `postgres:17-alpine` | 需要 `btree_gist` 与 `pg_trgm` 扩展 |
| Redis | `redis:7-alpine` | AOF 持久化、`maxmemory 256mb`、`volatile-lru` |
| Nginx | `nginx:1.27-alpine` | 托管前端静态资源并同源代理 `/api` 与 WebSocket |
| Node.js | 24（Dockerfile / CI） | 前端构建 |
| Docker Compose | v2+ | 全服务编排 |

> `frontend/package.json` 未声明 `engines`，Node 24 来自 `frontend/Dockerfile` 与 CI 配置，属于实际使用版本而非强制约束。

---

## 4. 代码结构

### 4.1 目录总览

```text
CampusHub/
├── backend/
│   ├── app/                        # 后端应用
│   │   ├── main.py                 # ★ 应用入口：路由、CORS、异常处理、WebSocket
│   │   ├── config.py               # 环境变量配置（pydantic-settings）
│   │   ├── db.py                   # 引擎、会话、get_db、init_db
│   │   ├── models.py               # 7 张业务表的 ORM 与约束
│   │   ├── schemas.py              # 请求/响应 Pydantic 模型
│   │   ├── auth.py                 # 注册登录、PBKDF2、JWT、权限依赖
│   │   ├── services.py             # ★ 核心事务业务层（REST 与 Agent 共用）
│   │   ├── cache.py                # Redis 缓存、代数失效、租约锁、指标
│   │   ├── tasks.py                # Celery 应用与 4 个任务
│   │   ├── agent.py                # ★ LangGraph Agent、工具、审计、补偿
│   │   ├── agent_routes.py         # /api/agent 路由
│   │   ├── seed.py                 # 合成数据 CLI
│   │   └── migrate.py              # 初始迁移 CLI
│   ├── tests/                      # conftest + 7 个测试模块
│   ├── migrations/001_initial.sql  # 初始 schema 快照
│   ├── Dockerfile
│   ├── pyproject.toml              # 包元数据、pytest、ruff 配置
│   ├── requirements.lock           # 生产依赖（精确版本）
│   └── requirements-test.lock      # 测试依赖（引用生产锁 + pytest/ruff）
├── frontend/
│   ├── src/
│   │   ├── main.tsx                # ★ 前端入口
│   │   ├── App.tsx                 # ★ 应用壳与全部页面组件（2232 行）
│   │   ├── api.ts                  # 类型化 fetch 客户端与工具函数
│   │   ├── Chart.tsx               # ECharts 封装（懒加载）
│   │   ├── AgentResults.tsx        # Agent 结构化结果卡片
│   │   ├── styles.css              # 全站样式（3031 行）
│   │   ├── test-setup.ts
│   │   └── *.test.tsx              # 4 个测试文件
│   ├── index.html
│   ├── vite.config.ts              # 开发代理 + Vitest 配置
│   ├── nginx.conf                  # 静态资源、/api 代理、WS Upgrade
│   ├── Dockerfile                  # 多阶段：node 构建 → nginx 运行
│   ├── package.json / package-lock.json
│   └── tsconfig.json
├── scripts/                        # 压测、冒烟、查询计划、OpenAPI 导出
├── docs/                           # 设计、接口、部署、测试与报告
├── artifacts/                      # 历史实测产物（日志、JSON、XML）
├── compose.yaml                    # 全服务编排
├── Makefile                        # 常用命令封装
├── .env.example                    # 环境变量模板
├── .github/workflows/ci.yml        # CI
├── README.md                       # 英文版
└── README.zh-CN.md                 # 中文版（本文件）
```

### 4.2 按功能分组

#### 入口文件

| 文件 | 作用 |
|---|---|
| `backend/app/main.py` | 创建 FastAPI 实例；注册 `/api` 路由与 Agent 路由；CORS；`SQLAlchemyError` → 503；`/api/health`；`/api/ws` WebSocket |
| `backend/app/agent_routes.py` | `/api/agent/chat`、`/api/agent/operations`、`/api/agent/operations/{id}/rollback` |
| `backend/app/migrate.py` | `python -m app.migrate` 执行事务内建库 |
| `backend/app/seed.py` | `python -m app.seed` 生成可复现演示数据 |
| `frontend/src/main.tsx` | 挂载 React 到 `#root` |
| `frontend/src/App.tsx` | 应用外壳、导航、通知中心、WebSocket 连接与四个页面 |

#### 核心源码（后端）

| 文件 | 职责 | 关键实现 |
|---|---|---|
| `services.py` | 全部业务事务：资源、预约、候补、通知、统计 | `mutation()` 统一提交/回滚；`lock_resource()` 行锁；`promote_waitlist()` FIFO 晋升；`analytics()` 聚合 |
| `agent.py` | 意图解析、工具调用、审计、补偿 | `parse_demo()` 正则指令；`Intent` 严格 schema；`StateGraph` 三节点；`rollback_operation()` 版本校验 |
| `models.py` | 数据模型 | `ExcludeConstraint`、部分唯一索引、CHECK 约束、索引 |
| `auth.py` | 身份与权限 | PBKDF2-SHA256（210000 次）、JWT HS256、`current_user` / `require_admin` |
| `cache.py` | Redis 集成 | `campushub:resource:generation` 代数失效、`SET NX EX` 租约锁 + Lua 解锁、命中计数 |
| `tasks.py` | 异步任务 | outbox 发布、30 分钟提醒、结束预约、每日统计（advisory lock + upsert） |
| `db.py` | 连接与初始化 | 连接池 15/溢出 30、会话时区 UTC、`init_db()` 建扩展与索引 |
| `schemas.py` | 输入契约 | `extra="forbid"`；`TimeRange` 强制带时区 |

#### 核心源码（前端）

| 组件（均在 `App.tsx`，除标注外） | 职责 |
|---|---|
| `App` | 登录态恢复、侧边栏/顶栏、通知轮询、WebSocket 重连与页面切换 |
| `Auth` | 登录 / 注册表单，错误展示，不提供管理员自选 |
| `Discover` | 资源搜索（300ms 防抖）、类型筛选、分页、资源提交入口 |
| `BookingModal`（导出） | 预约/改期/候补弹窗；可用性检查；幂等键管理；提交期间锁定 |
| `ResourceModal` | 提交或编辑资源（管理员） |
| `Bookings` | 即将使用 / 历史预约、改期、取消确认、候补列表与撤回 |
| `AnalyticsPage`（导出） | 管理员统计页；图表 option 构建；15 秒轮询 |
| `Agent`（导出） | 聊天、快捷指令、操作记录、回滚确认、资源卡片联动预约弹窗 |
| `api.ts` | `request/post/patch`、`ApiError`、401 广播、时间格式化、`kindLabels` |
| `Chart.tsx` | 按需注册 ECharts 模块，`ResizeObserver` 自适应 |
| `AgentResults.tsx` | 校验并渲染搜索结果与预约详情卡片 |

#### 配置

| 文件 | 内容 |
|---|---|
| `.env.example` | 端口、密码、JWT、CORS、缓存、Agent 模式模板 |
| `compose.yaml` | postgres / redis / migrate / seed / api / worker / beat / frontend |
| `Makefile` | `up` / `demo` / `down` / `logs` / `test` / `benchmark` / `openapi` |
| `backend/pyproject.toml` | 包元数据、pytest `testpaths`、ruff `line-length=100`、lint 规则 |
| `frontend/vite.config.ts` | `/api` 代理（含 `ws`）、Vitest jsdom |
| `frontend/tsconfig.json` | ES2022、`strict`、`noUnusedLocals/Parameters` |
| `frontend/nginx.conf` | SPA fallback、`/api` 反代、WebSocket Upgrade、静态资源缓存 7 天 |
| `backend/Dockerfile` | `python:3.12-slim`，非 root 用户 `campus`（uid 10001） |
| `frontend/Dockerfile` | `node:24-alpine` 构建 → `nginx:1.27-alpine` 运行 |
| `.github/workflows/ci.yml` | 后端、前端、镜像三个 job |
| `.gitignore` | 忽略 `.env`、`.venv`、`node_modules`、`dist`、日志等 |

#### 依赖清单

| 文件 | 说明 |
|---|---|
| `backend/requirements.lock` | 76 行，生产依赖精确版本 |
| `backend/requirements-test.lock` | `-r requirements.lock` + coverage / pytest / ruff |
| `frontend/package.json` | 脚本与直接依赖 |
| `frontend/package-lock.json` | npm 锁定树（CI 使用 `npm ci`） |

#### 测试

| 文件 | 覆盖内容 |
|---|---|
| `backend/tests/conftest.py` | 强制独立 `_test` 数据库与 Redis db15；每例清表；用户/资源/时段夹具 |
| `test_business.py` | 认证权限、资源缓存与生命周期、预约冲突/幂等/相邻时段、改期保留原时段、候补 FIFO、并发抢占、数据库约束负例、WebSocket、统计权限 |
| `test_agent.py` | 指令解析、请求幂等、预约与回滚、冲突审计、改期恢复、资源提交归档、候补补偿、LLM 适配 stub |
| `test_agent_results.py` | 显式时区与跨日时段、回复中的资源/地点/时间/分页说明 |
| `test_analytics_updates.py` | 未来预约与取消的订单指标、两种统计口径、修订号、Redis 离线管理员事件 |
| `test_jobs_and_resilience.py` | 密码与 token 失败、Redis 故障回源、重复预约防护、outbox 幂等、提醒/到期/统计、健康检查降级 |
| `test_daily_snapshot.py` | 预约改日后旧日期快照被清理 |
| `test_seed.py` | 种子重复执行幂等、描述面向用户 |
| `frontend/src/App.test.tsx` | 登录/注册契约、时间校验、409 转候补、网络错误、模态框焦点、滚动清理 |
| `frontend/src/BookingModal.test.tsx` | 业务拒绝后更换幂等键；网络失败保留键；改时间换键 |
| `frontend/src/Agent.test.tsx` | 卡片→弹窗→Agent 预约/候补、冲突重试编号、维护资源禁用、详情与快捷按钮 |
| `frontend/src/Analytics.test.tsx` | 刷新保留数据、失败保留旧口径、15 秒轮询与后台暂停 |

#### 文档

| 文件 | 内容 |
|---|---|
| `docs/requirements.md` | 需求覆盖与验收矩阵 |
| `docs/database-design.md` | ER 图、约束、索引、事务顺序、统计口径、合成数据 |
| `docs/api.md` | 认证、资源、预约、候补、通知、WebSocket、统计、Agent |
| `docs/agent-design.md` | LangGraph 流程、两种模式、审计状态机、补偿边界 |
| `docs/deployment.md` | Compose 部署、环境变量、本地开发、备份恢复、故障排查、CI |
| `docs/test-report.md` | 功能验证与测试报告（2026-11-18） |
| `docs/performance-report.md` | HTTP / 缓存性能评估（2026-11-14） |
| `docs/query-plan-report.md` | PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` 实测 |
| `docs/bug-fix-report.md` | A–D 四项 BUG 的修复与部署验证 |
| `docs/openapi.json` | 20 条路径的接口契约快照 |

#### 资源与实测产物

| 路径 | 内容 |
|---|---|
| `frontend/src/styles.css` | 设计变量、布局、组件样式、响应式规则 |
| `frontend/index.html` | 中文页面壳、主题色、描述 |
| `artifacts/pytest.log`、`pytest.xml` | 后端测试记录 |
| `artifacts/coverage.json`、`coverage.xml` | 覆盖率明细 |
| `artifacts/vitest.xml`、`frontend-test.log` | 前端测试记录 |
| `artifacts/performance.json` | 并发冲突、缓存延迟与吞吐 |
| `artifacts/query-plans.json` | 查询计划原始输出 |
| `artifacts/smoke.json`、`smoke-web.json` | 部署冒烟结果（API / 同源 Web 入口） |
| `artifacts/compose-status.json`、`compose-startup-final.log` | 服务健康状态 |
| `artifacts/bug-review/` | 修复版的后端/前端测试、镜像构建、部署专项与浏览器验证记录 |
| `artifacts/source-manifest.json` | 源文件 SHA-256 清单 |

### 4.3 数据模型

| 表 | 作用 | 关键约束 |
|---|---|---|
| `users` | 用户与角色 | `email` 唯一；`role IN ('student','admin')` |
| `resources` | 自习室 / 会议室 / 设备 | `kind`、`status` 枚举；`capacity` 1–500；`version > 0`；`(status, kind, id)` 索引 |
| `bookings` | 预约 | `end_at > start_at`；`(user_id, idempotency_key)` 唯一；GiST 排斥约束防重叠 |
| `waitlist` | 候补队列 | 状态枚举；`waiting` 状态下同用户/资源/时段的**部分唯一索引** |
| `notifications` | 通知 + durable outbox | `event_key` 唯一；`delivered_at IS NULL` 表示待发布 |
| `daily_stats` | 每日统计投影 | `(resource_id, day)` 唯一；计数非负 |
| `audit_logs` | Agent / API 操作审计 | `request_id` 唯一；保存前后 JSON 快照 |
| `schema_migrations` | 迁移版本 | 由 `init_db()` 创建并写入版本 1 |

`bookings` 的核心约束等价于：

```sql
EXCLUDE USING gist (
    resource_id WITH =,
    tstzrange(start_at, end_at, '[)') WITH &&
) WHERE (status = 'confirmed');
```

半开区间允许 `14:00–15:00` 与 `15:00–16:00` 相邻而不冲突。

---

## 5. 内部模块关系

### 5.1 运行时架构

```mermaid
flowchart LR
    SPA["React SPA<br/>App.tsx + ECharts"]
    NG["Nginx :80<br/>静态资源 + /api 代理"]
    API["FastAPI main.py<br/>REST + WebSocket"]
    AG["agent.py<br/>LangGraph"]
    SVC["services.py<br/>事务业务层"]
    PG[("PostgreSQL 17")]
    RD[("Redis 7")]
    BEAT["Celery beat"]
    WORKER["Celery worker"]

    SPA -->|HTTP| NG
    SPA <-->|WebSocket| NG
    NG --> API
    API --> AG
    API --> SVC
    AG --> SVC
    SVC --> PG
    SVC --> RD
    BEAT -->|定时投递| RD
    RD -->|broker| WORKER
    WORKER --> PG
    WORKER -->|publish 通知| RD
    RD -->|唤醒订阅| API
```

关键点：**REST 与 Agent 共享 `services.py`**，因此鉴权、校验、事务、冲突约束与候补规则只有一份实现；Agent 不直接访问数据库，也不能执行 SQL 或指定其他用户。

### 5.2 预约主流程

```mermaid
flowchart TD
    A["POST /api/bookings"] --> B["JWT 认证 + Pydantic 校验<br/>（时区必填、幂等键 ≥8 位）"]
    B --> C{"幂等键已存在？"}
    C -->|"是且参数相同"| D["返回原预约"]
    C -->|"是但参数不同"| E["409"]
    C -->|否| F["validate_slot<br/>时长 ≤8h、未来、≤90 天"]
    F --> G["Redis 资源租约锁<br/>（失败则跳过，不阻断）"]
    G --> H["事务：SELECT resource FOR UPDATE"]
    H --> I{"资源 active？"}
    I -->|否| J["409 资源不可预约"]
    I -->|是| K{"时段冲突？"}
    K -->|是| L["409，提示可加入候补"]
    K -->|否| M["写 booking + notification + audit"]
    M --> N["COMMIT"]
    N --> O["写 Redis 预约快照"]
```

并发下即使多个请求同时通过冲突检查，数据库排斥约束仍会让多余请求失败，`mutation()` 将 SQLSTATE `23P01` 转换为 `409`。

### 5.3 候补晋升

取消或改期在**同一资源事务**内调用 `promote_waitlist()`：

1. 按 `(created_at, id)` 加锁读取 `waiting` 记录；
2. 已过开始时间的置为 `expired`；
3. 资源非 `active` 或时段仍冲突则跳过；
4. 否则创建预约（幂等键 `waitlist:{id}`），状态置 `promoted`，写入 `waitlist_promoted` 通知。

一次释放可晋升多个互不重叠的候补；冲突的后续候补保留。取消接口返回 `promoted_booking_ids`。

### 5.4 通知链路

1. 业务事务内写入 `notifications`（`event_key` 唯一，天然去重）。
2. Celery `dispatch_notifications` 每 2 秒扫描 `delivered_at IS NULL` 的记录，`SKIP LOCKED` 加锁后发布到 `campushub:notifications:{user_id}`，并记录 `delivered_at`。
3. WebSocket 以 **PostgreSQL 增量查询为事实来源**，Redis Pub/Sub 仅用于唤醒轮询；因此 Redis 掉线后仍能补投，客户端按通知 `id` 去重。
4. 前端 30 秒轮询 `/notifications` 作为最终兜底。

### 5.5 Agent 执行与补偿

- `plan`：解析意图（demo 正则或 LLM 结构化输出），先持久化 `AuditLog`。
- `execute`：按 `intent.action` 选择 `StructuredTool`，只传入工具声明过的参数。
- `format`：把业务结果转成中文回复，同时返回结构化 `result` 供前端渲染卡片。
- 状态迁移：`running → succeeded / failed / needs_review`；回滚时 `succeeded → rolling_back → rolled_back / succeeded / needs_review`。
- `request_id` 相同且消息相同时重放已保存结果；不同消息返回 `409`。
- 回滚前校验操作者、版本与实体状态；不满足条件返回 `409`，不强行修改。

### 5.6 统计口径

| 指标组 | 时间字段 | 是否含未来 |
|---|---|---|
| 订单摘要（总量、有效量、取消量、取消率、预约时长） | `bookings.created_at` | 包含未来预约 |
| 历史图表、类型分布、热门资源、小时热度、利用率 | `bookings.start_at` | 不包含 |
| `daily_stats` 投影 | `bookings.start_at`（UTC 日期） | 不包含 |

`utilization_rate = 历史非取消预约小时数 / (当前 active 资源数 × 天数 × 24)`，是全时开放假设下的近似值。`/api/analytics` 直接从 `bookings` 聚合，`daily_stats` 是 Celery 维护的可重算投影。

---

## 6. 运行环境要求

| 项目 | 要求 |
|---|---|
| 主机平台 | macOS、Linux，或启用 WSL2 后端的 Windows 10/11（Docker Desktop）。 |
| Docker（推荐路径） | macOS / Windows 用 Docker Desktop；Linux 用 Docker Engine + Compose 插件。Compose v2+。 |
| `make`（可选，Unix） | macOS/Linux/WSL2 的快捷命令；Windows 使用 8.1 的 PowerShell 命令。 |
| Python（仅本地后端与测试） | 3.12，CI 与镜像使用该版本。 |
| Node.js（仅本地前端与测试） | 24，Dockerfile 与 CI 使用该版本。Vite 7 接受 20.19+ 或 22.12+。 |
| PostgreSQL | Compose 已提供（17，含 `btree_gist`、`pg_trgm`）。仅在 Compose 之外直接运行后端时需要自行安装。 |
| Redis | Compose 已提供（7）。仅在 Compose 之外直接运行后端时需要自行安装。 |
| 浏览器 | 支持 WebSocket、`ResizeObserver` 与 ES2022 的现代浏览器。 |
| 磁盘 | 预留数 GB 空间用于镜像、构建缓存与依赖。 |
| 网络 | 首次构建会从 Docker Hub、PyPI 与 npm 拉取内容；若网络受限，请先配置镜像源。 |
| 可选 | OpenAI 兼容 API Key（仅 `AGENT_MODE=llm`）。 |

快速开始只需要 Docker。Python、Node、PostgreSQL、Redis 只用于本地开发与测试；其中 PostgreSQL 与 Redis 由 Compose 提供。

命令分为 bash/zsh（macOS、Linux、WSL2）与 PowerShell（Windows）两种写法。Docker 路径两者都适用。Windows 上本地后端开发请使用 WSL2 并照 Unix 命令执行。Windows 请先安装 WSL2（`wsl --install`）并启用 Docker Desktop 的 WSL2 后端，再执行本文档中的 PowerShell 代码块。

继续之前，先确认 Docker 可用：

```bash
docker info
docker compose version
```

两条命令都必须成功。本地开发还需检查：

```bash
python3 --version   # 3.12
node --version      # 20.19+ 或 22.12+
```

若检查失败，请通过系统包管理器或官方安装包安装 Docker Desktop / Docker Engine + Compose、Python 3.12、Node 20.19+/22.12+。只用 Docker 的用户只需要 Docker。

默认端口：Web `8080`、API `8000`、PostgreSQL `5432`、Redis `6379`。若端口被占用，修改 `.env` 中的 `WEB_PORT` / `API_PORT` / `POSTGRES_PORT` / `REDIS_PORT`，并同步 `CORS_ORIGINS`；容器内部端口保持不变。

本项目没有托管在线演示，文档中的地址只在你本地启动后可用。

---

## 7. 安装与配置

### 7.1 环境变量

| 变量 | 默认值（模板 / 代码） | 说明 |
|---|---|---|
| `POSTGRES_PASSWORD` | `campushub-local`（模板） | Compose 数据库密码；已有数据卷时修改需同步数据库 |
| `JWT_SECRET` | 必填 | JWT 签名密钥。生产环境少于 32 字符会拒绝启动，但模板里的占位值长度足够通过校验，必须手动替换 |
| `JWT_TTL_MINUTES` | `120` | token 有效期 |
| `CORS_ORIGINS` | `http://localhost:8080,http://localhost:5173` | HTTP 与 WebSocket 允许的 Origin，逗号分隔 |
| `CACHE_TTL` | `60` | 资源查询缓存秒数 |
| `POSTGRES_PORT` / `REDIS_PORT` | `5432` / `6379` | 宿主机映射端口 |
| `API_PORT` / `WEB_PORT` | `8000` / `8080` | 宿主机映射端口 |
| `APP_ENV` | `production`（模板）/ `development`（代码） | `production` 时校验 JWT 密钥 |
| `AGENT_MODE` | `demo` | `demo` 或 `llm` |
| `OPENAI_API_KEY` | 空 | 仅 `llm` 模式需要 |
| `OPENAI_MODEL` | `gpt-4.1-mini` | 仅 `llm` 模式使用 |
| `DATABASE_URL` | 见模板 | 本地直跑时的 SQLAlchemy 连接串，必须与 `POSTGRES_PORT`、`POSTGRES_PASSWORD` 一致 |
| `REDIS_URL` | `redis://localhost:6379/0` | 缓存、锁、Celery 连接，本地运行时必须与 `REDIS_PORT` 一致 |
| `SEED_DAYS` | `60`（`config.py`，未写入模板） | 种子历史天数 |

前端相关（构建/开发期）：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `VITE_API_BASE` | `/api` | 前端请求前缀；容器内由 Nginx 同源代理 |
| `API_PROXY_TARGET` | `http://127.0.0.1:8000` | 仅 Vite 开发代理使用 |

测试相关：

测试读取 `TEST_DATABASE_URL` 与 `TEST_REDIS_URL`。下面的代码默认值来自另一套开发配置，与 Compose 端口不一致；请显式设置（见 9.2）。

| 变量 | 代码默认值 | 说明 |
|---|---|---|
| `TEST_DATABASE_URL` | `postgresql+psycopg://campushub:campushub-local@localhost:55432/campushub_test` | 必须以 `_test` 结尾，否则测试直接报错退出 |
| `TEST_REDIS_URL` | `redis://localhost:56379/15` | 必须是 Redis db15，否则测试拒绝运行 |

### 7.2 配置步骤

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
# 将输出写入 .env 的 JWT_SECRET，然后核对：
grep '^JWT_SECRET=' .env
```

Windows PowerShell：

```powershell
Copy-Item .env.example .env

$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
# 将输出写入 .env 的 JWT_SECRET，然后核对：
Select-String -Path .env -Pattern '^JWT_SECRET='
```

模板里的占位值超过 32 字符，能通过生产的长度校验；不替换就会带着公开已知的密钥启动。若没有 `openssl`，使用任意不少于 32 字符的随机字符串即可。Windows 上请以 UTF-8（无 BOM）+ LF 换行保存 `.env`；BOM 或 CRLF 可能破坏第一个键，或在变量值末尾留下回车符。

- `.env` 已被 `.gitignore` 忽略，需从 `.env.example` 复制创建。
- 若 `8080/8000/5432/6379` 被占用，四个宿主机端口与所有依赖值必须一起改。示例：

```bash
WEB_PORT=18080
API_PORT=18000
POSTGRES_PORT=15432
REDIS_PORT=16379
CORS_ORIGINS=http://localhost:18080,http://localhost:5173
DATABASE_URL=postgresql+psycopg://campushub:campushub-local@localhost:15432/campushub
REDIS_URL=redis://localhost:16379/0
```

- `CORS_ORIGINS` 必须包含浏览器的实际 Origin（含端口）。通过 Nginx 同源的 REST 请求不受影响，但 WebSocket 握手会被拒绝。
- 容器内部端口固定为 `5432/6379/8000/80`，改宿主机端口不影响服务间通信。

---

## 8. 启动方式

### 8.1 Docker Compose（推荐）

前置：Docker 已运行（`docker info` 成功）且 `.env` 已创建。`make` 是可选的。

```bash
cp .env.example .env
# 把 JWT_SECRET 设为随机值；`openssl rand -hex 32` 可生成一个
make demo
```

Windows PowerShell 用 `Copy-Item` 代替 `cp`，设置好 `JWT_SECRET`（7.2 提供 PowerShell 生成命令），再执行下方的两条 `docker compose` 命令：

```powershell
Copy-Item .env.example .env
```

`make demo` 等价于：

```bash
docker compose up --build -d
docker compose --profile demo run --rm seed
```

没有安装 `make` 时，直接执行这两条命令即可。

访问（默认端口；若改过 `WEB_PORT` / `API_PORT` 请替换）：

- 前端：`http://localhost:8080`
- API 文档：`http://localhost:8000/docs`
- 健康检查：`http://localhost:8000/api/health`

首次构建会拉取两个镜像并下载 Python、npm 依赖，视网络可能需要数分钟到数十分钟。

常用命令：

| 命令 | 作用 |
|---|---|
| `make up` | 构建并后台启动全部服务 |
| `make demo` | 启动并执行一次种子（`demo` profile） |
| `make down` | 停止服务，保留数据卷 |
| `make logs` | 跟随 `api` / `worker` / `beat` 日志 |
| `docker compose ps` | 查看服务与健康状态 |

没有 `make` 时，对应命令为 `docker compose down`、`docker compose logs -f --tail=100 api worker beat` 与 `docker compose ps`。

服务职责：

| 服务 | 说明 |
|---|---|
| `postgres` | 业务数据；健康检查 `pg_isready` |
| `redis` | 缓存、锁、Celery broker/backend |
| `migrate` | 一次性执行 `python -m app.migrate`，成功后退出 |
| `seed` | `demo` profile，显式执行，不在每次启动时自动填充 |
| `api` | Uvicorn，2 worker |
| `worker` | Celery worker，并发 2 |
| `beat` | Celery beat，调度周期任务 |
| `frontend` | Nginx 托管静态资源并代理 API |

### 8.2 本地开发（后端）

以下步骤用于在 Docker 之外运行后端；只用 Compose 时可直接跳过。Windows 请在 WSL2 中执行本节并照 Unix 命令操作。先创建 `.env`：即使只启动 `postgres` 和 `redis`，Compose 也会解析整个文件，缺少 `JWT_SECRET` 会直接报错。

```bash
cp .env.example .env          # 先替换 JWT_SECRET
docker compose up -d postgres redis

python3 --version             # 必须为 3.12 或更高
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.lock
.venv/bin/python -m pip install --no-deps -e ./backend

set -a; source .env; set +a   # 把仓库根目录的值导入当前 shell
cd backend
../.venv/bin/python -m app.migrate
../.venv/bin/python -m app.seed
../.venv/bin/uvicorn app.main:app --reload --port 8000
```

另开终端时，需要再次导入同一个文件：

```bash
cd backend
set -a; source ../.env; set +a
../.venv/bin/celery -A app.tasks.celery_app worker --loglevel=INFO --pool=solo
../.venv/bin/celery -A app.tasks.celery_app beat --loglevel=INFO --schedule=/tmp/campushub-celerybeat
```

`app/config.py` 只在当前工作目录查找 `.env`。在 `backend/` 下启动时不会自动读取仓库根目录的 `.env`，所以每个终端都要显式导入；否则 Celery 会退回代码默认值（`campushub:campushub@localhost:5432`、Redis `6379`）。

> macOS 直接运行 worker 使用 `--pool=solo`；Linux 容器使用默认并发模型。

### 8.3 本地开发（前端）

以下命令在 PowerShell、macOS/Linux 与 WSL2 中通用。

```bash
node --version   # 20.19+ 或 22.12+
cd frontend
npm ci
npm run dev
```

默认 Vite 端口 `5173`，`/api` 代理到 `http://127.0.0.1:8000`。若后端使用其他端口：

```bash
API_PROXY_TARGET=http://127.0.0.1:9000 npm run dev -- --host 127.0.0.1 --port 5173
```

Windows PowerShell：

```powershell
$env:API_PROXY_TARGET = "http://127.0.0.1:9000"
npm run dev -- --host 127.0.0.1 --port 5173
```

同时需保证 `CORS_ORIGINS` 包含实际访问的 Origin。

### 8.4 常见问题

| 现象 | 原因与处理 |
|---|---|
| `required variable JWT_SECRET is missing` | 没有 `.env`。先执行 `cp .env.example .env`（PowerShell 用 `Copy-Item .env.example .env`），再运行任何 `docker compose` 命令。 |
| `'cp' is not recognized` | 当前是 PowerShell，改用 `Copy-Item .env.example .env`。 |
| `npm.ps1 cannot be loaded because running scripts is disabled` | 在 PowerShell 执行 `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` 后重试。 |
| 演示账号登录返回 `401` | 尚未执行种子。运行 `docker compose --profile demo run --rm seed`。 |
| `/api/health` 返回 `503` | PostgreSQL 未就绪。检查 `docker compose ps postgres` 与 `docker compose logs postgres`。 |
| `port is already allocated` | 端口被其他进程占用。按 7.2 同时修改宿主端口与所有依赖值。 |
| `make: command not found` | Windows 用 8.1 的两条 `docker compose` 命令；macOS 可安装 make（Xcode Command Line Tools）。 |
| `python3: command not found`，或版本低于 3.12 | 在 macOS/Linux/WSL2 安装 Python 3.12+；原生 Windows 的命令是 `python`，但后端应在 WSL2 中运行。 |
| `npm: command not found` | 安装 Node 20.19+ 或 22.12+；仅本地前端开发与测试需要。 |
| WebSocket 一直未连接 | `CORS_ORIGINS` 未包含浏览器实际 Origin（协议、主机、端口）。修改后重启 API。 |
| 首次构建像卡住了 | 正在下载镜像与依赖。用 `docker compose ps` 查看进度，网络不佳时重试。 |
| `database "campushub_test" already exists` | 跳过 `createdb`，测试会复用已有数据库。 |

---

## 9. 构建与测试

### 9.1 命令速查

| 目的 | 命令 |
|---|---|
| 完整测试（先完成 9.2 的准备） | `make test` |
| 后端 lint | `.venv/bin/ruff check backend/app backend/tests scripts` |
| 后端格式检查 | `.venv/bin/ruff format --check backend/app backend/tests scripts` |
| 后端测试 + 覆盖率门禁（先完成 9.2） | `cd backend && ../.venv/bin/pytest --cov=app --cov-report=term-missing --cov-fail-under=80` |
| 前端类型检查 | `cd frontend && npm run lint` |
| 前端格式检查 | `cd frontend && npm run format:check` |
| 前端测试 | `cd frontend && npm test` |
| 前端生产构建 | `cd frontend && npm run build` |
| 性能基准（会覆盖 `artifacts/performance.json` 与 `docs/performance-report.md`） | `.venv/bin/python scripts/benchmark.py --base-url http://localhost:8000` |
| 导出 OpenAPI（会覆盖 `docs/openapi.json`） | `.venv/bin/python scripts/export_openapi.py --url http://localhost:8000/openapi.json` |
| 部署冒烟 | 见 9.4 |
| 修复专项验证 | 见 9.4 |
| 查询计划采集 | 见 9.4 |

命令按 Unix shell 编写。Windows PowerShell 5.1 请把 `&&` 换成 `;`，或逐行执行；PowerShell 7 支持 `&&`。原生 Windows 还需把 `.venv/bin/` 换成 `.venv\Scripts\`。

### 9.2 测试准备（全新检出）

`make test` 假设 `.venv` 与 `frontend/node_modules` 已存在，后端测试还需要独立数据库。Windows 请在 WSL2 中执行本节（`make` 仅适用于 Unix）。先启动 PostgreSQL（`docker compose up -d postgres`），再执行一次（`npm ci` 需要 Node 20.19+ 或 22.12+）：

```bash
# 1. 前端依赖（make test 会调用 npm 脚本）
cd frontend && npm ci && cd ..

# 2. 在 Compose 的 PostgreSQL 中创建测试库
docker compose exec -T postgres createdb -U campushub campushub_test
# 数据库已存在时跳过此行。

# 3. 指向宿主机端口（默认值如下）
export TEST_DATABASE_URL='postgresql+psycopg://campushub:campushub-local@localhost:5432/campushub_test'
export TEST_REDIS_URL='redis://localhost:6379/15'

# 4. 运行
make test
```

没有 `make` 时，按 9.1 的顺序逐条执行对应命令。两条 `export` 必须与 `make test` 在同一个 shell 中执行。

如果改过 `POSTGRES_PORT` 或 `REDIS_PORT`，替换两个 URL 中的端口。`TEST_DATABASE_URL` 必须以 `_test` 结尾，`TEST_REDIS_URL` 必须使用 db15，否则测试拒绝运行。

### 9.3 测试说明

- `make test` 会依次执行：脚本 Ruff → 后端 Ruff + pytest（覆盖率 ≥80%）→ 前端类型检查 + 格式 + Vitest + 构建。
- 后端测试是**真实 PostgreSQL / Redis 集成测试**，不使用 SQLite 替身。
- `conftest.py` 在每个用例前 `TRUNCATE` 业务表并 `flushdb`，**绝不能指向演示或生产库**。
- 前端测试使用 Vitest + jsdom + Testing Library，覆盖交互与幂等键行为。

### 9.4 维护脚本

以下命令使用 8.2 创建的虚拟环境，并要求 Compose 服务已启动。原生 Windows 需把 `.venv/bin/python` 换成 `.venv\Scripts\python.exe`；WSL2 保持 Unix 路径。冒烟脚本走 Nginx 同源入口，`--base-url` 与 `--origin` 都填前端地址：

```bash
.venv/bin/python scripts/smoke_test.py \
  --base-url http://localhost:8080 \
  --redis-url redis://localhost:6379/0 \
  --origin http://localhost:8080
```

需要已生成的演示账号；脚本会创建并归档一个测试资源，并覆盖 `artifacts/smoke.json`。

```bash
.venv/bin/python scripts/verify_bug_fixes.py \
  --base-url http://localhost:8080 --origin http://localhost:8080

DATABASE_URL='postgresql+psycopg://campushub:campushub-local@localhost:5432/campushub' \
  .venv/bin/python scripts/explain.py
```

端口不同请替换。`verify_bug_fixes.py` 写入 `artifacts/bug-review/deployed-check.json`；`explain.py` 会覆盖 `artifacts/query-plans.json` 与 `docs/query-plan-report.md`。

### 9.5 构建产物

- 后端镜像：`campushub-backend:local`（`python:3.12-slim`，非 root 运行）。
- 前端镜像：多阶段构建，产物输出到 Nginx 的 `/usr/share/nginx/html`。
- 本地前端构建输出 `frontend/dist/`（已 gitignore）。

---

## 10. 演示数据与账号

`python -m app.seed` 默认参数：`--days 60 --users 150 --resources 48 --seed 20261114`。在 `backend/` 下用虚拟环境执行，或通过 Compose：

```bash
cd backend
set -a; source ../.env; set +a
../.venv/bin/python -m app.seed

# 或服务已启动时：
docker compose --profile demo run --rm seed
```

`make demo` 已包含一次种子执行。

| 角色 | 邮箱 | 密码 |
|---|---|---|
| 学生 | `student@campus.edu` | `Student123!` |
| 管理员 | `admin@campus.edu` | `Admin123!` |

特性：

- 固定随机种子，结果可复现；重复执行**不会**清表或重复插入已存在的记录。
- 48 项资源按三类轮转；约每 23 项有 1 项处于 `maintenance`。
- 历史预约按工作日/周末、考试周前后与资源热度加权，同一个资源的历史时段保持非重叠。
- 生成少量未来 `confirmed` 预约，便于演示冲突与候补。
- 结束时调用 `compute_daily_stats` 重算统计投影。

> 演示账号仅适用于本地合成数据环境。

---

## 11. 注意事项与已知边界

1. **资源是独占单位**：`capacity` 只描述房间人数或设备数量，不支持同一房间按座位并行预约。
2. **时间必须带时区**：接口要求 ISO 8601 带偏移量；数据库统一以 `timestamptz` 存储。Agent 的相对日期按 `Asia/Shanghai` 解析，普通预约弹窗按浏览器本地时区展示。
3. **测试库隔离**：测试会清空表与 Redis db15；`TEST_DATABASE_URL` 必须以 `_test` 结尾，否则直接拒绝运行。
4. **生产密钥校验**：`APP_ENV=production` 时，`JWT_SECRET` 少于 32 字符或等于内置开发默认值，应用会在启动阶段抛出 `RuntimeError`。`.env.example` 的占位值超过 32 字符，能通过校验，必须手动替换。
5. **Redis 不是正确性来源**：Redis 故障时资源检索回源数据库、租约锁自动跳过、通知由数据库补取；预约冲突仍由 PostgreSQL 排斥约束保证。
6. **降级与失败语义**：数据库不可用时健康检查返回 `503`；仅 Redis 不可用时返回 `200` 且 `status=degraded`。
7. **统计口径不同**：订单摘要按 `created_at`（含未来预约），历史图表按 `start_at`（不含未来）；页面与 `period` 字段均有说明。
8. **Agent demo 模式能力有限**：仅识别文档列出的中文指令模板，不是开放式语言理解；`llm` 模式需要 `OPENAI_API_KEY`。
9. **补偿不是"撤销"**：回滚保留原审计与已发送通知；取消预约、撤回候补不提供自动逆转（可能已触发候补晋升）。
10. **列表上限**：预约与候补各返回最近 500 条，通知 200 条，Agent 操作记录 100 条；接口未提供分页参数。
11. **种子不清库**：`seed` 只补充缺失数据；如需重建演示环境，应显式处理数据卷（`docker compose down -v` 会删除业务数据，仅用于可丢弃环境）。
12. **登录态存储**：token 保存在 `sessionStorage`，关闭标签页即失效；401 会触发全局登出事件。
13. **CI 范围**：工作流覆盖后端 lint/测试/覆盖率、前端检查与构建、镜像构建，不包含自动部署。
14. **性能数据仅代表测试环境**：性能与查询计划来自 2026-11-14 的合成数据与测试环境硬件，不代表生产容量。
15. **端口与 Origin 是联动的**：改动 `WEB_PORT` 后必须把新 Origin 写入 `CORS_ORIGINS`，否则同源 REST 仍可用，但 WebSocket 握手会被拒绝。
16. **维护脚本会写入仓库**：`benchmark.py` 覆盖 `artifacts/performance.json` 与 `docs/performance-report.md`；`smoke_test.py` 覆盖 `artifacts/smoke.json`；`explain.py` 覆盖 `artifacts/query-plans.json` 与 `docs/query-plan-report.md`；`export_openapi.py` 覆盖 `docs/openapi.json`。
17. **首次构建需要网络**：镜像会下载 Python wheel 与 npm 包，通常需要数分钟，网络慢时更久。

---

## 12. 文档与实测记录

### 12.1 设计文档

以下设计与报告文档均为中文。

| 文档 | 内容 |
|---|---|
| [数据库设计](docs/database-design.md) | ER 图、约束、索引、事务顺序、统计定义 |
| [接口说明](docs/api.md) | 认证、资源、预约、候补、通知、WebSocket、统计、Agent |
| [Agent 设计](docs/agent-design.md) | LangGraph 流程、审计状态机、幂等与补偿边界 |
| [部署运维](docs/deployment.md) | Compose、本地开发、环境变量、备份恢复、故障排查 |
| [需求验收矩阵](docs/requirements.md) | 需求与实现位置、验收方式 |
| [OpenAPI 快照](docs/openapi.json) | 20 条路径 |

### 12.2 实测记录（`artifacts/`）

`artifacts/` 保存了各项检查的原始输出，可用于对照复现；下表为其中的关键结果。

| 指标 | 记录值 | 日期 |
|---|---|---|
| 后端测试 | 45 passed，无失败/跳过 | 2026-11-18 |
| 后端行覆盖率 | 95.11%（1330 语句 / 1265 覆盖） | 2026-11-18 |
| 前端测试 | 23 passed，4 个测试文件 | 2026-11-18 |
| 同资源同时段 20 并发 | `{"201": 1, "409": 19}`，恰好一个成功 | 2026-11-14 |
| 暖缓存 100 请求 | 100% 命中，p95 5.105 ms，274.722 req/s（串行） | 2026-11-14 |
| 冷缓存 10 请求 | 平均 9.553 ms，p95 18.194 ms | 2026-11-14 |
| Compose 服务 | api / frontend / postgres / redis / worker healthy，beat running | 2026-11-18 |
| 部署冒烟 | 预约→冲突→候补→取消→晋升、WebSocket、Agent、四类任务全部通过 | 2026-11-18 |

对应报告：[测试报告](docs/test-report.md)、[性能评估](docs/performance-report.md)、[查询计划](docs/query-plan-report.md)、[BUG 修复报告](docs/bug-fix-report.md)。

---

## 13. 项目范围与限制

当前版本聚焦资源预约、候补、通知与运营分析。以下能力不在当前版本范围内，或需要部署方自行补充：

| 项目 | 说明 |
|---|---|
| 许可证 | 未提供 LICENSE 文件，使用与分发前需与维护者确认授权 |
| 国际化 | 界面与文案仅中文 |
| 多校区 / 多租户 | 单一资源池，未实现租户或校区隔离 |
| 监控与告警 | 仅提供 `/api/health` 与容器日志，未接入 Prometheus 等系统 |
| 数据保留 | 通知与审计日志持续增长，未实现归档或清理任务 |
| 列表分页 | 预约、候补、通知与操作记录使用固定上限，无分页参数 |
| 生产部署 | 未提供 TLS、域名与反向代理的完整部署清单 |
| 真实 LLM 调用 | 设置 `AGENT_MODE=llm` 并提供 `OPENAI_API_KEY` |
| 浏览器与无障碍 | 未提供兼容性矩阵与无障碍审计报告 |



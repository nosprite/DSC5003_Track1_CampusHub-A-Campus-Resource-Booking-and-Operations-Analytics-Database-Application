# 部署与运维手册（macOS）

## 完整 Docker Compose 部署

需要 Docker Desktop 和 Docker Compose v2，首次启动需要拉取镜像。先启动 Docker Desktop，等待 `docker info` 成功。

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
# 将输出写入 .env 的 JWT_SECRET，并设置数据库密码
# 若 8080/8000/5432/6379 已被占用，修改 WEB_PORT/API_PORT/POSTGRES_PORT/REDIS_PORT
docker compose config --quiet
docker compose up --build -d
docker compose --profile demo run --rm seed
docker compose ps
```

默认访问 Web `http://localhost:8080`、API `http://localhost:8000/docs`。本次开发机 `.env` 使用 Web 58080、API 58000、PostgreSQL 55432、Redis 56379，不影响 Docker 网络内部端口。

服务职责：postgres 保存业务数据；redis 提供缓存、分布式锁与 Celery broker；migrate 在事务内建库并记录迁移版本；api 提供 REST 和 WebSocket；worker 执行任务；beat 调度；frontend 通过 Nginx 同源代理 API。api/worker/beat 等待数据库、Redis 和初始迁移完成。seed 为显式 demo profile，避免每次生产重启填充演示数据。

`docker compose down` 停止本项目但保留卷。`down -v` 会删除本项目业务数据卷，只能用于明确需要重建的可丢弃环境。

## 环境变量

| 变量 | 含义 |
|---|---|
| DATABASE_URL | 本地直跑 SQLAlchemy 连接；Compose 内部根据数据库密码自动设置 |
| POSTGRES_PASSWORD | Compose PostgreSQL 密码，改变既有卷密码需在数据库中同步修改 |
| REDIS_URL | API缓存、锁、Celery broker/backend连接 |
| JWT_SECRET | JWT 签名密钥；各环境独立随机值 |
| JWT_TTL_MINUTES | token 有效期，默认120分钟 |
| CORS_ORIGINS | HTTP/WebSocket允许Origin，逗号分隔；包含实际前端地址 |
| CACHE_TTL | 资源查询缓存秒数，默认60 |
| AGENT_MODE | demo 指令解析 / llm 结构化模型解析 |
| OPENAI_API_KEY / OPENAI_MODEL | 仅llm模式需要的提供方密钥与模型名 |
| APP_ENV | production启用生产启动配置校验 |

生产入口应由反向代理提供 TLS，并把服务端口限制在可信网络。密钥放部署环境而非 Git；演示账号只在合成数据环境使用。容器内使用普通用户运行 API 和任务进程。

## macOS 本地开发

可以只把 PostgreSQL 和 Redis 放在 Docker，其余进程直接运行：

```bash
docker compose up -d postgres redis
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.lock
.venv/bin/python -m pip install --no-deps -e ./backend
cp .env.example .env  # 若已有.env请直接编辑，避免覆盖
set -a
source .env
set +a
cd backend
../.venv/bin/python -m app.migrate
../.venv/bin/python -m app.seed
../.venv/bin/uvicorn app.main:app --reload --port 8000
```

另开终端，加载同一 `.env` 后在 backend 目录运行：

```bash
../.venv/bin/celery -A app.tasks.celery_app worker --loglevel=INFO --pool=solo
../.venv/bin/celery -A app.tasks.celery_app beat --loglevel=INFO --schedule=/tmp/campushub-celerybeat
```

macOS 直接运行 worker 使用 `--pool=solo`，Compose Linux 容器使用常规 worker。再在 frontend 执行 `npm ci && npm run dev`；Vite 的 `/api` 代理默认指向 `http://127.0.0.1:8000`；本机隔离端口用 `API_PROXY_TARGET=http://127.0.0.1:58000 npm run dev -- --host 127.0.0.1 --port 5173`。本次访问 `http://127.0.0.1:5173`，避免 localhost IPv6 命中其他应用；CORS_ORIGINS 需要包含实际前端 Origin。

## 迁移与数据

当前版本包含初始版本1迁移，命令 `python -m app.migrate` 可重复执行且受 PostgreSQL advisory lock 保护。`create_all()` 只负责首次建库；后续升级必须新增显式版本 SQL，先备份并在副本验证。

`python -m app.seed --days 60 --users 150 --resources 48` 生成可复现业务数据。种子不以清表方式重建，已有数据不会被自动删除。正式测试请使用独立 `campushub_test` 数据库，不要连接演示或生产数据库；测试用例可能删除测试表数据。

## 备份恢复

```bash
mkdir -p artifacts/backups
docker compose exec -T postgres pg_dump -U campushub -d campushub -Fc > artifacts/backups/campushub.dump
# 恢复到新数据库，避免覆盖当前数据库
docker compose exec -T postgres createdb -U campushub campushub_restore
docker compose exec -T postgres pg_restore -U campushub -d campushub_restore --no-owner < artifacts/backups/campushub.dump
```

备份包含通知和审计记录。定期在独立数据库执行恢复演练。Redis 有持久卷和 AOF，但缓存并非数据事实来源；重建缓存不应改变预约正确性。Celery broker 数据丢失后，通知 outbox 会由周期任务重新扫描；数据库中记录的提醒状态与事件键防止重复业务通知。

## 监控与故障处理

```bash
docker compose ps
docker compose logs --tail=100 api worker beat
curl http://localhost:8000/api/health
docker compose exec worker celery -A app.tasks.celery_app inspect ping
```

- 数据库不可用：健康检查返回503；检查连接、密码、磁盘和postgres日志。
- Redis不可用：健康为degraded；查询回源数据库，事务冲突约束继续生效。恢复后检查worker重连及通知outbox。
- 通知未即时到达：先检查GET通知收件箱，再检查WebSocket第一帧token、Origin和worker/beat；离线通知可从数据库补取。
- 预约409：刷新资源和预约版本，使用新幂等键提交新的业务意图；不要无限重试覆盖冲突。
- 端口占用：修改 `.env` 的宿主机端口并同步 CORS_ORIGINS；容器内部仍使用5432/6379/8000/80。
- 重建API后前端502：Nginx已配置Docker内置DNS动态解析api服务，避免缓存旧容器IP；检查 `/api/health` 与实际API上游，不能仅测试静态首页。
- 模型调用失败：llm模式返回503，不会退化为任意工具执行；可显式切回demo模式或使用预约页面。

## CI 与发布

工作流在 GitHub push/PR 后分别运行后端 PostgreSQL/Redis 测试及覆盖率门禁、前端类型检查/测试/构建、Compose配置校验和容器镜像构建。需要将本项目根目录作为仓库根；若作为子目录推送，需同步修改工作流路径。当前不会自动推送镜像或部署到外部环境。

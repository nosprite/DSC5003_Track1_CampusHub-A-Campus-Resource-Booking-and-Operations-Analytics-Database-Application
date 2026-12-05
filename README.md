# CampusHub — Campus Shared Resource Booking & Operations Analytics

CampusHub is a shared-resource booking system for universities. It covers the full lifecycle of **study rooms, meeting rooms, and shared equipment**: search, booking, waitlisting, notifications, and operations analytics. The project is positioned as **Track 1 · Database Application Development**, with emphasis on PostgreSQL constraints and transactions, Redis caching and distributed locking, Celery background jobs, and an auditable LangGraph agent with scoped compensation.

Stack: React 19 + TypeScript + ECharts / FastAPI / PostgreSQL 17 / SQLAlchemy 2 / Redis 7 / Celery / LangChain + LangGraph.

## Group Information

**Table 1. Team member information**

| Student No. | Student Full Name | Undergraduate Major |
|---|---|---|
| 60203962 | DING Ze | Information Management and Information System |
| 60607133 | FANG Rongbing | Statistics |
| 60192863 | HUANG Xinyan | Internet of Things Engineering |
| 60964726 | HUO Xinran | Computer Science |
| 61091158 | LI Zhuowei | Building Environment and Energy Application Engineering |
| 60053132 | LU Ziyan | Statistics and Data Science |

## Quick start

The Docker path works on macOS, Linux, and Windows. Python and Node are only for local development and tests. Run all commands from the project root.

### macOS / Linux / WSL2

```bash
cp .env.example .env

# Generate a signing secret, then put it on the JWT_SECRET line in .env:
openssl rand -hex 32

make demo        # or the two docker compose commands below
```

### Windows (PowerShell)

```powershell
Copy-Item .env.example .env

# Generate a signing secret, then put it on the JWT_SECRET line in .env:
$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
($bytes | ForEach-Object { $_.ToString("x2") }) -join ""

docker compose up --build -d
docker compose --profile demo run --rm seed
```

If `make` is not available on macOS/Linux, run the same two `docker compose` commands shown in the Windows block.

Open `http://localhost:8080` and sign in with `student@campus.edu` / `Student123!`. The first run downloads base images, Python wheels, and npm packages, so it can take from several minutes to tens of minutes on a slow connection. Stop the stack with `docker compose down`. If a port is occupied, see Section 7.2; for local development and tests, see Sections 8 and 9.

---

## 1. Overview

Study rooms, meeting rooms, and projectors on campus are often managed through paper sign-up sheets or scattered spreadsheets. The result is double booking, idle capacity, and little visibility into usage. CampusHub consolidates **resource → time slot → booking → waitlist → notification → analytics** into one system:

- **Exclusive resource booking.** A resource can have only one confirmed booking in any given interval. `capacity` describes room headcount or equipment quantity; seats are not booked in parallel within one room.
- **Correctness enforced by the database.** A PostgreSQL `btree_gist` exclusion constraint rejects overlapping intervals, so conflicts cannot occur even if Redis is down or a write bypasses the service layer.
- **Automatic waitlist flow.** A conflicting request can join a FIFO waitlist. When a cancellation or reschedule frees a slot, eligible waiters are promoted inside the same transaction.
- **Operational visibility.** Administrators can inspect daily, per-category, per-resource, and hourly aggregates, and receive live change notifications over WebSocket.
- **Conversational assistant.** Chinese-language commands cover search, booking, reschedule, cancellation, waitlisting, resource submission, and notification lookup. Every write goes through the same service layer and leaves an audit trail with verifiable compensation.

---

## 2. Features

### 2.1 Students

| Capability | Details |
|---|---|
| Registration / login | Registration always creates a `student`; JWT Bearer authentication; token stored in browser `sessionStorage` |
| Resource search | Keyword search over name / location / description, category filter (study room / meeting room / equipment), pagination (9 items per page in the UI) |
| Resource submission | Any authenticated user can submit a shared resource and becomes its `owner` |
| Booking | Timezone required, start time within 90 days, maximum 8 hours per booking, idempotency key to prevent duplicates |
| Conflict handling | An occupied slot returns `409`; the UI keeps the input and offers a "join waitlist" action |
| Reschedule / cancel | Only confirmed, not-yet-started bookings can be changed; `version` provides optimistic locking against stale pages |
| Waitlist | FIFO queue for occupied intervals; withdrawable; promotion creates a booking and a notification |
| Notification center | Durable notifications plus WebSocket push; 30-second polling as a fallback |
| Assistant | Natural-language queries and writes, with clickable resource cards and full booking details |

### 2.2 Administrators

| Capability | Details |
|---|---|
| Resource maintenance | `PATCH /resources/{id}` updates a resource; `maintenance` / `archived` is rejected while unfinished bookings exist |
| Archiving | Administrators can archive any resource from the UI; owners can archive their own resources via `POST /resources/{id}/archive` (the UI exposes the control to administrators) |
| Operations analytics | 7 / 30 / 90-day ranges; order summary, daily trend, category mix, top-10 resources, 24-hour heatmap |
| Live refresh | Student bookings and cancellations trigger `analytics_changed`, so the admin page refreshes automatically (with 15-second polling and focus-refresh fallbacks) |
| Cache metrics | `GET /api/admin/cache-metrics` exposes Redis hits, misses, hit rate, and cache generation |

### 2.3 Platform capabilities

- **Agent intents:** `search`, `bookings`, `book`, `reschedule`, `cancel`, `waitlist`, `submit`, `notifications`, `help`.
- **Two parsing modes:** `AGENT_MODE=demo` is a deterministic Chinese command parser that needs no API key; `AGENT_MODE=llm` uses OpenAI structured output.
- **Audit trail:** `audit_logs` stores the intent, before/after snapshots, entity ID, version, error, and graph-node trace.
- **Scoped compensation:** new booking → cancel, reschedule → restore the previous slot, resource submission → archive, new waitlist entry → withdraw. Cancellation has no automatic reversal.
- **Background jobs:** notification outbox dispatch, upcoming-booking reminders, booking completion, and daily statistics rebuilds.
- **Health check:** `GET /api/health` reports PostgreSQL and Redis status separately.

---

## 3. Tech Stack & External Dependencies

### 3.1 Backend

| Dependency | Version (`requirements.lock`) | Purpose |
|---|---|---|
| Python | `>=3.12` (`pyproject.toml`) | Runtime |
| FastAPI | 0.162.7 | REST and WebSocket framework |
| Uvicorn | 0.54.0 | ASGI server |
| SQLAlchemy | 2.0.57 | ORM, transactions, constraint declarations |
| psycopg | 3.3.9 | PostgreSQL driver |
| Pydantic / pydantic-settings | 2.14.3 / 2.16.3 | Request validation and configuration |
| Redis client | 6.4.0 | Cache, lease locks, Celery broker/backend |
| Celery | 5.7.0 | Background jobs and scheduling |
| PyJWT | 2.15.1 | HS256 tokens |
| LangChain | 1.5.0 | `StructuredTool` wrappers |
| langchain-openai | 1.8.0 | Structured output in LLM mode |
| LangGraph | 1.2.22 | `plan → execute → format` state graph |
| httpx | 0.28.1 | Test client and HTTP calls in scripts |

### 3.2 Frontend

| Dependency | Version (`package.json`) | Purpose |
|---|---|---|
| React / React DOM | ^19.2.0 | UI |
| TypeScript | ^5.9.0 | Type checking (`strict`) |
| ECharts | ^6.0.0 | Analytics charts (modular imports, lazy-loaded) |
| lucide-react | ^0.468.0 | Icons |
| Vite | ^7.2.0 | Dev server and production build |
| Vitest | ^4.0.0 | Unit and component tests |
| Testing Library | ^16.3.0 (React) | Interaction tests |
| jsdom | ^27.0.0 | Test DOM environment |
| Prettier | ^3.10.1 | Formatting checks |

### 3.3 Infrastructure

| Component | Version / image | Notes |
|---|---|---|
| PostgreSQL | `postgres:17-alpine` | Requires `btree_gist` and `pg_trgm` |
| Redis | `redis:7-alpine` | AOF persistence, `maxmemory 256mb`, `volatile-lru` |
| Nginx | `nginx:1.27-alpine` | Serves the SPA and proxies `/api` and WebSocket on the same origin |
| Node.js | 24 (Dockerfile / CI) | Frontend build |
| Docker Compose | v2+ | Orchestrates all services |

> `frontend/package.json` does not declare `engines`; Node 24 comes from `frontend/Dockerfile` and CI, so it reflects the version actually used rather than an enforced constraint.

---

## 4. Code Structure

### 4.1 Directory layout

```text
CampusHub/
├── backend/
│   ├── app/                        # Backend application
│   │   ├── main.py                 # ★ App entry: routes, CORS, error handling, WebSocket
│   │   ├── config.py               # Environment settings (pydantic-settings)
│   │   ├── db.py                   # Engine, sessions, get_db, init_db
│   │   ├── models.py               # ORM models and constraints for 7 tables
│   │   ├── schemas.py              # Pydantic request/response models
│   │   ├── auth.py                 # Registration, login, PBKDF2, JWT, role dependencies
│   │   ├── services.py             # ★ Transactional business layer (REST + Agent)
│   │   ├── cache.py                # Redis cache, generation invalidation, lease locks, metrics
│   │   ├── tasks.py                # Celery app and 4 tasks
│   │   ├── agent.py                # ★ LangGraph agent, tools, audit, compensation
│   │   ├── agent_routes.py         # /api/agent routes
│   │   ├── seed.py                 # Synthetic data CLI
│   │   └── migrate.py              # Initial migration CLI
│   ├── tests/                      # conftest + 7 test modules
│   ├── migrations/001_initial.sql  # Initial schema snapshot
│   ├── Dockerfile
│   ├── pyproject.toml              # Package metadata, pytest, ruff
│   ├── requirements.lock           # Pinned production dependencies
│   └── requirements-test.lock      # Test dependencies (includes the production lock)
├── frontend/
│   ├── src/
│   │   ├── main.tsx                # ★ Frontend entry
│   │   ├── App.tsx                 # ★ App shell and all page components (2,232 lines)
│   │   ├── api.ts                  # Typed fetch client and helpers
│   │   ├── Chart.tsx               # ECharts wrapper (lazy-loaded)
│   │   ├── AgentResults.tsx        # Renders structured agent results
│   │   ├── styles.css              # Global styles (3,031 lines)
│   │   ├── test-setup.ts
│   │   └── *.test.tsx              # 4 test files
│   ├── index.html
│   ├── vite.config.ts              # Dev proxy + Vitest config
│   ├── nginx.conf                  # Static assets, /api proxy, WS upgrade
│   ├── Dockerfile                  # Multi-stage: node build → nginx runtime
│   ├── package.json / package-lock.json
│   └── tsconfig.json
├── scripts/                        # Benchmarks, smoke tests, query plans, OpenAPI export
├── docs/                           # Design, API, deployment, test and performance reports
├── artifacts/                      # Recorded outputs (logs, JSON, XML)
├── compose.yaml                    # Service orchestration
├── Makefile                        # Command shortcuts
├── .env.example                    # Environment variable template
├── .github/workflows/ci.yml        # CI
├── README.md                       # This file (English)
└── README.zh-CN.md                 # Chinese README
```

### 4.2 Grouped by function

#### Entry points

| File | Role |
|---|---|
| `backend/app/main.py` | Creates the FastAPI app; mounts `/api` and the agent router; CORS; maps `SQLAlchemyError` to 503; `/api/health`; `/api/ws` WebSocket |
| `backend/app/agent_routes.py` | `/api/agent/chat`, `/api/agent/operations`, `/api/agent/operations/{id}/rollback` |
| `backend/app/migrate.py` | `python -m app.migrate` runs the transactional schema setup |
| `backend/app/seed.py` | `python -m app.seed` generates reproducible demo data |
| `frontend/src/main.tsx` | Mounts React into `#root` |
| `frontend/src/App.tsx` | App shell, navigation, notification center, WebSocket connection, and the four pages |

#### Backend core

| File | Responsibility | Key implementation |
|---|---|---|
| `services.py` | All business transactions: resources, bookings, waitlist, notifications, analytics | `mutation()` commit/rollback wrapper; `lock_resource()` row lock; `promote_waitlist()` FIFO promotion; `analytics()` aggregation |
| `agent.py` | Intent parsing, tool invocation, audit, compensation | `parse_demo()` regex commands; strict `Intent` schema; three-node `StateGraph`; `rollback_operation()` version checks |
| `models.py` | Data model | `ExcludeConstraint`, partial unique indexes, CHECK constraints, indexes |
| `auth.py` | Identity and access control | PBKDF2-SHA256 (210,000 iterations), JWT HS256, `current_user` / `require_admin` |
| `cache.py` | Redis integration | `campushub:resource:generation` invalidation, `SET NX EX` lease lock with Lua unlock, hit counters |
| `tasks.py` | Background jobs | Outbox dispatch, 30-minute reminders, booking completion, daily stats (advisory lock + upsert) |
| `db.py` | Connections and bootstrap | Pool 15 / overflow 30, UTC session timezone, `init_db()` creates extensions and indexes |
| `schemas.py` | Input contracts | `extra="forbid"`; `TimeRange` requires an explicit timezone |

#### Frontend core

| Component (all in `App.tsx` unless noted) | Responsibility |
|---|---|
| `App` | Session recovery, sidebar/topbar, notification polling, WebSocket reconnect, page switching |
| `Auth` | Login and registration, error display, no self-assigned admin role |
| `Discover` | Debounced search (300 ms), category filter, pagination, resource submission |
| `BookingModal` (exported) | Booking, reschedule, and waitlist dialog; availability check; idempotency-key lifecycle; locked while submitting |
| `ResourceModal` | Submit or edit a resource (admin edit) |
| `Bookings` | Upcoming/history tabs, reschedule, cancel confirmation, waitlist list with withdraw |
| `AnalyticsPage` (exported) | Admin analytics; chart option builders; 15-second polling |
| `Agent` (exported) | Chat, quick commands, operation history, rollback confirmation, resource-card handoff to the booking dialog |
| `api.ts` | `request/post/patch`, `ApiError`, 401 broadcast, date formatting, `kindLabels` |
| `Chart.tsx` | Registers only the needed ECharts modules; `ResizeObserver` for responsiveness |
| `AgentResults.tsx` | Validates and renders search results and booking detail cards |

#### Configuration

| File | Contents |
|---|---|
| `.env.example` | Ports, password, JWT, CORS, cache, agent mode |
| `compose.yaml` | postgres / redis / migrate / seed / api / worker / beat / frontend |
| `Makefile` | `up` / `demo` / `down` / `logs` / `test` / `benchmark` / `openapi` |
| `backend/pyproject.toml` | Package metadata, pytest `testpaths`, ruff `line-length=100`, lint rules |
| `frontend/vite.config.ts` | `/api` proxy (including WebSocket), Vitest jsdom |
| `frontend/tsconfig.json` | ES2022, `strict`, `noUnusedLocals/Parameters` |
| `frontend/nginx.conf` | SPA fallback, `/api` reverse proxy, WebSocket upgrade, 7-day asset cache |
| `backend/Dockerfile` | `python:3.12-slim`, non-root user `campus` (uid 10001) |
| `frontend/Dockerfile` | `node:24-alpine` build → `nginx:1.27-alpine` runtime |
| `.github/workflows/ci.yml` | Three jobs: backend, frontend, images |
| `.gitignore` | Ignores `.env`, `.venv`, `node_modules`, `dist`, logs |

#### Dependency manifests

| File | Notes |
|---|---|
| `backend/requirements.lock` | 76 lines of pinned production dependencies |
| `backend/requirements-test.lock` | `-r requirements.lock` plus coverage, pytest, and ruff |
| `frontend/package.json` | Scripts and direct dependencies |
| `frontend/package-lock.json` | npm lockfile (CI uses `npm ci`) |

#### Tests

| File | Coverage |
|---|---|
| `backend/tests/conftest.py` | Enforces a dedicated `_test` database and Redis db15; truncates tables per test; provides user/resource/slot fixtures |
| `test_business.py` | Auth and permissions, resource cache and lifecycle, booking conflicts/idempotency/adjacent slots, reschedule preserving the original slot, waitlist FIFO, concurrent races, database constraint negative cases, WebSocket, analytics permissions |
| `test_agent.py` | Command parsing, request idempotency, booking and rollback, conflict audit, reschedule restore, resource submission/archiving, waitlist compensation, LLM adapter stub |
| `test_agent_results.py` | Explicit timezones and cross-day intervals, resource/location/time details and pagination notes in replies |
| `test_analytics_updates.py` | Order metrics for future bookings and cancellations, two analytics cohorts, revision hints, admin events with Redis offline |
| `test_jobs_and_resilience.py` | Password and token failures, Redis outage fallback, duplicate-booking protection, outbox idempotency, reminders/expiration/stats, degraded health check |
| `test_daily_snapshot.py` | Moves a booking to another day and verifies the stale snapshot is removed |
| `test_seed.py` | Repeated seeding is idempotent; descriptions are user-facing |
| `frontend/src/App.test.tsx` | Login/registration contract, time validation, 409 → waitlist, network errors, modal focus, scroll cleanup |
| `frontend/src/BookingModal.test.tsx` | New idempotency key after a business rejection; key retained on network failure; new key after editing the interval |
| `frontend/src/Agent.test.tsx` | Card → dialog → agent booking/waitlist, retry IDs after conflicts, disabled maintenance resources, details and persistent quick actions |
| `frontend/src/Analytics.test.tsx` | Refresh keeps current data, failures keep the previous range, 15-second polling and background pause |

#### Documentation

| File | Contents |
|---|---|
| `docs/requirements.md` | Requirement-to-implementation and acceptance matrix |
| `docs/database-design.md` | ER diagram, constraints, indexes, transaction order, analytics definitions, seed data |
| `docs/api.md` | Auth, resources, bookings, waitlist, notifications, WebSocket, analytics, agent |
| `docs/agent-design.md` | LangGraph flow, two modes, audit state machine, compensation boundaries |
| `docs/deployment.md` | Compose deployment, environment variables, local development, backup/restore, troubleshooting, CI |
| `docs/test-report.md` | Functional verification and test report (2026-11-18) |
| `docs/performance-report.md` | HTTP and cache performance evaluation (2026-11-14) |
| `docs/query-plan-report.md` | PostgreSQL `EXPLAIN (ANALYZE, BUFFERS)` results |
| `docs/bug-fix-report.md` | Fixes and deployment verification for bugs A–D |
| `docs/openapi.json` | Contract snapshot with 20 paths |

#### Assets and recorded results

| Path | Contents |
|---|---|
| `frontend/src/styles.css` | Design tokens, layout, components, responsive rules |
| `frontend/index.html` | Chinese page shell, theme color, description |
| `artifacts/pytest.log`, `pytest.xml` | Backend test output |
| `artifacts/coverage.json`, `coverage.xml` | Coverage details |
| `artifacts/vitest.xml`, `frontend-test.log` | Frontend test output |
| `artifacts/performance.json` | Concurrency conflict, cache latency, and throughput |
| `artifacts/query-plans.json` | Raw query plans |
| `artifacts/smoke.json`, `smoke-web.json` | Deployment smoke results (API and same-origin web entry) |
| `artifacts/compose-status.json`, `compose-startup-final.log` | Service health |
| `artifacts/bug-review/` | Post-fix backend/frontend tests, image builds, targeted deployment checks, browser verification |
| `artifacts/source-manifest.json` | SHA-256 manifest of source files |

### 4.3 Data model

| Table | Purpose | Key constraints |
|---|---|---|
| `users` | Users and roles | Unique `email`; `role IN ('student','admin')` |
| `resources` | Study rooms, meeting rooms, equipment | Enumerated `kind` and `status`; `capacity` 1–500; `version > 0`; `(status, kind, id)` index |
| `bookings` | Reservations | `end_at > start_at`; unique `(user_id, idempotency_key)`; GiST exclusion prevents overlaps |
| `waitlist` | FIFO queue | Status enum; **partial unique index** on user/resource/interval while `waiting` |
| `notifications` | Notifications + durable outbox | Unique `event_key`; `delivered_at IS NULL` means pending |
| `daily_stats` | Daily aggregation projection | Unique `(resource_id, day)`; non-negative counters |
| `audit_logs` | Agent and API audit trail | Unique `request_id`; before/after JSON snapshots |
| `schema_migrations` | Migration versions | Created by `init_db()` and seeded with version 1 |

The core `bookings` constraint is equivalent to:

```sql
EXCLUDE USING gist (
    resource_id WITH =,
    tstzrange(start_at, end_at, '[)') WITH &&
) WHERE (status = 'confirmed');
```

The half-open interval allows `14:00–15:00` and `15:00–16:00` to be adjacent without conflict.

---

## 5. Module Relationships

### 5.1 Runtime architecture

```mermaid
flowchart LR
    SPA["React SPA<br/>App.tsx + ECharts"]
    NG["Nginx :80<br/>static assets + /api proxy"]
    API["FastAPI main.py<br/>REST + WebSocket"]
    AG["agent.py<br/>LangGraph"]
    SVC["services.py<br/>transactional layer"]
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
    BEAT -->|scheduled tasks| RD
    RD -->|broker| WORKER
    WORKER --> PG
    WORKER -->|publish notifications| RD
    RD -->|wake subscriptions| API
```

The key point: **REST and the agent share `services.py`**, so authentication, validation, transactions, conflict constraints, and waitlist rules have a single implementation. The agent never queries the database directly and cannot run SQL or act as another user.

### 5.2 Booking flow

```mermaid
flowchart TD
    A["POST /api/bookings"] --> B["JWT auth + Pydantic validation<br/>(timezone required, key ≥ 8 chars)"]
    B --> C{"Idempotency key exists?"}
    C -->|"yes, same payload"| D["Return the original booking"]
    C -->|"yes, different payload"| E["409"]
    C -->|no| F["validate_slot<br/>≤ 8h, in the future, ≤ 90 days"]
    F --> G["Redis resource lease lock<br/>(best-effort; skipped on failure)"]
    G --> H["Transaction: SELECT resource FOR UPDATE"]
    H --> I{"Resource active?"}
    I -->|no| J["409 resource unavailable"]
    I -->|yes| K{"Interval conflict?"}
    K -->|yes| L["409, suggest the waitlist"]
    K -->|no| M["Write booking + notification + audit"]
    M --> N["COMMIT"]
    N --> O["Cache booking snapshot in Redis"]
```

Under concurrency, even if several requests pass the application-level conflict check, the database exclusion constraint rejects the extras; `mutation()` maps SQLSTATE `23P01` to `409`.

### 5.3 Waitlist promotion

Cancellation and reschedule call `promote_waitlist()` **inside the same resource transaction**:

1. Lock and read `waiting` rows ordered by `(created_at, id)`;
2. Mark entries whose start time has passed as `expired`;
3. Skip entries if the resource is not `active` or the interval still conflicts;
4. Otherwise create a booking (idempotency key `waitlist:{id}`), mark the entry `promoted`, and write a `waitlist_promoted` notification.

A single release may promote several non-overlapping waiters; later conflicting entries remain queued. The cancellation response includes `promoted_booking_ids`.

### 5.4 Notification pipeline

1. The business transaction writes a row into `notifications` (unique `event_key` provides natural deduplication).
2. Celery `dispatch_notifications` scans `delivered_at IS NULL` every 2 seconds, locks rows with `SKIP LOCKED`, publishes to `campushub:notifications:{user_id}`, and records `delivered_at`.
3. The WebSocket uses **incremental PostgreSQL queries as the source of truth**; Redis Pub/Sub only wakes the poll loop. Notifications therefore survive a Redis outage, and clients deduplicate by `id`.
4. The frontend polls `/notifications` every 30 seconds as the final fallback.

### 5.5 Agent execution and compensation

- `plan`: parse the intent (deterministic parser or LLM structured output) and persist an `AuditLog` first.
- `execute`: select a `StructuredTool` by `intent.action` and pass only the arguments declared by that tool.
- `format`: turn the business result into a Chinese reply while returning structured `result` for the UI cards.
- State transitions: `running → succeeded / failed / needs_review`; rollback uses `succeeded → rolling_back → rolled_back / succeeded / needs_review`.
- Replaying the same `request_id` with the same message returns the stored result; a different message returns `409`.
- Rollback checks the actor, version, and entity state; unmet conditions return `409` instead of forcing a change.

### 5.6 Analytics definitions

| Metric group | Time field | Includes future? |
|---|---|---|
| Order summary (total, confirmed, cancelled, cancellation rate, booked hours) | `bookings.created_at` | Yes |
| Historical charts, category mix, popular resources, hourly heat, utilization | `bookings.start_at` | No |
| `daily_stats` projection | `bookings.start_at` (UTC date) | No |

`utilization_rate = historical non-cancelled hours / (current active resources × days × 24)`, an approximation that assumes round-the-clock availability. `/api/analytics` aggregates directly from `bookings`; `daily_stats` is a recomputable projection maintained by Celery.

---

## 6. Requirements

| Item | Requirement |
|---|---|
| Host platform | macOS, Linux, or Windows 10/11 with Docker Desktop (WSL2 backend). |
| Docker (recommended path) | Docker Desktop on macOS or Windows, or Docker Engine plus the Compose plugin on Linux. Compose v2+. |
| `make` (optional, Unix) | Shortcut commands for macOS/Linux/WSL2. On Windows, use the PowerShell commands in Section 8.1. |
| Python (local backend and tests only) | 3.12, the version used by CI and the images. |
| Node.js (local frontend and tests only) | 24, the version used by the Dockerfile and CI. Vite 7 accepts 20.19+ or 22.12+. |
| PostgreSQL | Provided by Compose (17, with `btree_gist` and `pg_trgm`). Install it yourself only when running the backend outside Compose. |
| Redis | Provided by Compose (7). Install it yourself only when running the backend outside Compose. |
| Browser | A modern browser with WebSocket, `ResizeObserver`, and ES2022 support. |
| Disk | Several GB free for images, build cache, and dependencies. |
| Network | The first build pulls from Docker Hub, PyPI, and npm; configure a registry mirror if these are blocked on your network. |
| Optional | An OpenAI-compatible API key (only for `AGENT_MODE=llm`). |

The quick start only needs Docker. Python, Node, PostgreSQL, and Redis are required only for local development and tests; Compose supplies PostgreSQL and Redis.

Commands are shown for bash/zsh (macOS, Linux, WSL2) and PowerShell (Windows). The Docker path works in both. For local backend development on Windows, use WSL2 and follow the Unix commands. On Windows, install WSL2 first (`wsl --install`) and enable Docker Desktop's WSL2 backend; then run the PowerShell blocks in this document.

Before continuing, confirm Docker is available:

```bash
docker info
docker compose version
```

Both commands must succeed. For local development, also check:

```bash
python3 --version   # 3.12
node --version      # 20.19+ or 22.12+
```

If a check fails, install Docker Desktop / Docker Engine + Compose, Python 3.12, or Node 20.19+/22.12+ from your platform's package manager or the official installers. Docker-only users need Docker alone.

Default ports: Web `8080`, API `8000`, PostgreSQL `5432`, Redis `6379`. If a port is taken, change `WEB_PORT` / `API_PORT` / `POSTGRES_PORT` / `REDIS_PORT` in `.env` and update `CORS_ORIGINS`; container-internal ports stay unchanged.

No hosted demo is included: the URLs in this document only exist after you start the stack locally.

---

## 7. Installation & Configuration

### 7.1 Environment variables

| Variable | Default (template / code) | Description |
|---|---|---|
| `POSTGRES_PASSWORD` | `campushub-local` (template) | Compose database password; changing it on an existing volume requires a matching database change |
| `JWT_SECRET` | required | JWT signing key. Production refuses to start below 32 characters, but the template value is long enough to pass — replace it manually. |
| `JWT_TTL_MINUTES` | `120` | Token lifetime |
| `CORS_ORIGINS` | `http://localhost:8080,http://localhost:5173` | Allowed HTTP and WebSocket origins, comma-separated |
| `CACHE_TTL` | `60` | Resource query cache TTL in seconds |
| `POSTGRES_PORT` / `REDIS_PORT` | `5432` / `6379` | Host port mappings |
| `API_PORT` / `WEB_PORT` | `8000` / `8080` | Host port mappings |
| `APP_ENV` | `production` (template) / `development` (code) | `production` enables JWT key validation |
| `AGENT_MODE` | `demo` | `demo` or `llm` |
| `OPENAI_API_KEY` | empty | Required only in `llm` mode |
| `OPENAI_MODEL` | `gpt-4.1-mini` | Used only in `llm` mode |
| `DATABASE_URL` | see template | SQLAlchemy URL for running the backend outside Compose; it must match `POSTGRES_PORT` and `POSTGRES_PASSWORD` |
| `REDIS_URL` | `redis://localhost:6379/0` | Cache, locks, and Celery; it must match `REDIS_PORT` for local runs |
| `SEED_DAYS` | `60` (`config.py`, not in the template) | Days of history generated by the seed |

Frontend (build/dev time):

| Variable | Default | Description |
|---|---|---|
| `VITE_API_BASE` | `/api` | API prefix; Nginx proxies it on the same origin in containers |
| `API_PROXY_TARGET` | `http://127.0.0.1:8000` | Vite dev proxy target only |

Tests:

The suite reads `TEST_DATABASE_URL` and `TEST_REDIS_URL`. The code defaults below come from a different development setup and do not match the Compose ports; set both explicitly (Section 9.2).

| Variable | Code default | Description |
|---|---|---|
| `TEST_DATABASE_URL` | `postgresql+psycopg://campushub:campushub-local@localhost:55432/campushub_test` | Must end in `_test`, otherwise the suite exits immediately |
| `TEST_REDIS_URL` | `redis://localhost:56379/15` | Must be Redis db15, otherwise the suite refuses to run |

### 7.2 Configuration steps

```bash
cp .env.example .env
python3 -c 'import secrets; print(secrets.token_urlsafe(48))'
# Set JWT_SECRET in .env to the printed value, then verify it:
grep '^JWT_SECRET=' .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env

$bytes = New-Object byte[] 32
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$rng.GetBytes($bytes)
($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
# Put the output on the JWT_SECRET line in .env, then inspect it:
Select-String -Path .env -Pattern '^JWT_SECRET='
```

The template value is longer than 32 characters, so the production length check accepts it. The app will start with a publicly known secret unless you replace it. If `openssl` is unavailable, use any random string of at least 32 characters. On Windows, save `.env` as UTF-8 without BOM and with LF line endings; a BOM or CRLF can break the first key or leave a trailing carriage return in values.

- `.env` is ignored by `.gitignore`; create it from `.env.example`.
- If `8080/8000/5432/6379` are occupied, change all four host ports and every dependent value together. Example:

```bash
WEB_PORT=18080
API_PORT=18000
POSTGRES_PORT=15432
REDIS_PORT=16379
CORS_ORIGINS=http://localhost:18080,http://localhost:5173
DATABASE_URL=postgresql+psycopg://campushub:campushub-local@localhost:15432/campushub
REDIS_URL=redis://localhost:16379/0
```

- `CORS_ORIGINS` must contain the exact browser origin, including the port. REST calls through Nginx still work without it, but WebSocket handshakes are rejected.
- Container-internal ports are fixed at `5432/6379/8000/80`; host port changes do not affect service-to-service traffic.

---

## 8. Running the Project

### 8.1 Docker Compose (recommended)

Prerequisite: Docker is running (`docker info` succeeds) and `.env` exists. `make` is optional.

```bash
cp .env.example .env
# Set JWT_SECRET in .env; `openssl rand -hex 32` prints a suitable value
make demo
```

On Windows PowerShell, use `Copy-Item` instead of `cp`, set `JWT_SECRET` (Section 7.2 has a PowerShell generator), then run the two `docker compose` commands below:

```powershell
Copy-Item .env.example .env
```

`make demo` is equivalent to:

```bash
docker compose up --build -d
docker compose --profile demo run --rm seed
```

If `make` is not installed, run those two commands directly.

Open (default ports; substitute your `WEB_PORT` / `API_PORT` if changed):

- Frontend: `http://localhost:8080`
- API docs: `http://localhost:8000/docs`
- Health: `http://localhost:8000/api/health`

The first build pulls both images and downloads Python and npm dependencies, so it can take from several minutes to tens of minutes on a slow connection.

Common commands:

| Command | Purpose |
|---|---|
| `make up` | Build and start all services in the background |
| `make demo` | Start services and run the seed once (`demo` profile) |
| `make down` | Stop services, keep volumes |
| `make logs` | Follow `api` / `worker` / `beat` logs |
| `docker compose ps` | Show services and health |

Without `make`, the equivalents are `docker compose down`, `docker compose logs -f --tail=100 api worker beat`, and `docker compose ps`.

Service responsibilities:

| Service | Notes |
|---|---|
| `postgres` | Business data; `pg_isready` health check |
| `redis` | Cache, locks, Celery broker/backend |
| `migrate` | Runs `python -m app.migrate` once and exits |
| `seed` | `demo` profile; run explicitly, never on every startup |
| `api` | Uvicorn with 2 workers |
| `worker` | Celery worker with concurrency 2 |
| `beat` | Celery beat scheduler |
| `frontend` | Nginx serving the SPA and proxying the API |

### 8.2 Local backend

These steps run the backend outside Docker; skip them if you only use Compose. On Windows, run this section inside WSL2 and follow the Unix commands. Create `.env` first: Compose interpolates the whole file even when you only start `postgres` and `redis`, and it aborts without `JWT_SECRET`.

```bash
cp .env.example .env          # edit JWT_SECRET first
docker compose up -d postgres redis

python3 --version             # must be 3.12 or newer
python3 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-test.lock
.venv/bin/python -m pip install --no-deps -e ./backend

set -a; source .env; set +a   # export the repo-root values into this shell
cd backend
../.venv/bin/python -m app.migrate
../.venv/bin/python -m app.seed
../.venv/bin/uvicorn app.main:app --reload --port 8000
```

In a second terminal, export the same file again:

```bash
cd backend
set -a; source ../.env; set +a
../.venv/bin/celery -A app.tasks.celery_app worker --loglevel=INFO --pool=solo
../.venv/bin/celery -A app.tasks.celery_app beat --loglevel=INFO --schedule=/tmp/campushub-celerybeat
```

`app/config.py` looks for `.env` in the current working directory. When you run from `backend/`, the repo-root `.env` is not auto-loaded, so every terminal must export it; otherwise Celery falls back to the code defaults (`campushub:campushub@localhost:5432`, Redis `6379`).

> On macOS, run the worker with `--pool=solo`; Linux containers use the default concurrency model.

### 8.3 Local frontend

These commands work in PowerShell, macOS/Linux, and WSL2.

```bash
node --version   # 20.19+ or 22.12+
cd frontend
npm ci
npm run dev
```

Vite listens on `5173` by default and proxies `/api` to `http://127.0.0.1:8000`. For a different backend port:

```bash
API_PROXY_TARGET=http://127.0.0.1:9000 npm run dev -- --host 127.0.0.1 --port 5173
```

Windows PowerShell:

```powershell
$env:API_PROXY_TARGET = "http://127.0.0.1:9000"
npm run dev -- --host 127.0.0.1 --port 5173
```

Make sure `CORS_ORIGINS` includes the actual frontend origin.

### 8.4 Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| `required variable JWT_SECRET is missing` | `.env` does not exist. Run `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`) before any `docker compose` command. |
| `'cp' is not recognized` | You are in PowerShell. Use `Copy-Item .env.example .env`. |
| `npm.ps1 cannot be loaded because running scripts is disabled` | Run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` in PowerShell, then retry. |
| `401` with the demo accounts | The seed has not run. Execute `docker compose --profile demo run --rm seed`. |
| `/api/health` returns `503` | PostgreSQL is not ready. Check `docker compose ps postgres` and `docker compose logs postgres`. |
| `port is already allocated` | Another process owns the port. Change the host ports and every dependent value together (Section 7.2). |
| `make: command not found` | Use the two `docker compose` commands in Section 8.1 (Windows), or install make (Xcode Command Line Tools on macOS). |
| `python3: command not found`, or a version below 3.12 | Install Python 3.12+ on macOS/Linux/WSL2. Native Windows uses `python`, but the backend should run in WSL2. |
| `npm: command not found` | Install Node 20.19+ or 22.12+; needed only for local frontend work and tests. |
| The WebSocket stays disconnected | `CORS_ORIGINS` does not contain the exact browser origin (scheme, host, port). Update it and restart the API. |
| The first build appears stalled | It is downloading images and dependencies. Check progress with `docker compose ps` and retry on a better connection. |
| `database "campushub_test" already exists` | Skip `createdb`; the suite reuses it. |

---

## 9. Build & Test

### 9.1 Command reference

| Goal | Command |
|---|---|
| Full suite (complete 9.2 first) | `make test` |
| Backend lint | `.venv/bin/ruff check backend/app backend/tests scripts` |
| Backend format check | `.venv/bin/ruff format --check backend/app backend/tests scripts` |
| Backend tests with coverage gate (after 9.2) | `cd backend && ../.venv/bin/pytest --cov=app --cov-report=term-missing --cov-fail-under=80` |
| Frontend type check | `cd frontend && npm run lint` |
| Frontend format check | `cd frontend && npm run format:check` |
| Frontend tests | `cd frontend && npm test` |
| Frontend production build | `cd frontend && npm run build` |
| Benchmark (rewrites `artifacts/performance.json` and `docs/performance-report.md`) | `.venv/bin/python scripts/benchmark.py --base-url http://localhost:8000` |
| Export OpenAPI (rewrites `docs/openapi.json`) | `.venv/bin/python scripts/export_openapi.py --url http://localhost:8000/openapi.json` |
| Deployment smoke test | see 9.4 |
| Bug-fix verification | see 9.4 |
| Query plan capture | see 9.4 |

Commands use a Unix shell. In Windows PowerShell 5.1, replace `&&` with `;` or run each command on its own line; Windows PowerShell 7 supports `&&`. On native Windows, replace `.venv/bin/` with `.venv\Scripts\`.

### 9.2 Test setup (clean checkout)

`make test` assumes `.venv` and `frontend/node_modules` already exist, and the backend suite needs a dedicated database. On Windows, run this section in WSL2 (`make` is Unix-only). Start PostgreSQL first (`docker compose up -d postgres`), then run this once (Node 20.19+ or 22.12+ is required for `npm ci`):

```bash
# 1. Frontend dependencies (make test invokes npm scripts)
cd frontend && npm ci && cd ..

# 2. Dedicated test database in the Compose PostgreSQL
docker compose exec -T postgres createdb -U campushub campushub_test
# Skip this line if the database already exists.

# 3. Point the suite at your exposed ports (defaults shown)
export TEST_DATABASE_URL='postgresql+psycopg://campushub:campushub-local@localhost:5432/campushub_test'
export TEST_REDIS_URL='redis://localhost:6379/15'

# 4. Run everything
make test
```

Without `make`, run the individual commands in Section 9.1 in the same order. Run the two `export` lines in the same shell as `make test`.

If you changed `POSTGRES_PORT` or `REDIS_PORT`, substitute them in the two URLs. `TEST_DATABASE_URL` must end in `_test`, and `TEST_REDIS_URL` must use database 15; otherwise the suite refuses to run.

### 9.3 Test notes

- `make test` runs, in order: script Ruff → backend Ruff + pytest (coverage ≥ 80%) → frontend type check + format + Vitest + build.
- Backend tests are **real PostgreSQL / Redis integration tests**, not SQLite substitutes.
- `conftest.py` truncates business tables and calls `flushdb` before every test; **never point it at a demo or production database**.
- Frontend tests use Vitest + jsdom + Testing Library and cover interaction and idempotency-key behavior.

### 9.4 Maintenance scripts

The commands below use the virtualenv from Section 8.2 and a running Compose stack. Windows users running natively should replace `.venv/bin/python` with `.venv\Scripts\python.exe`; WSL2 users keep the Unix paths. The smoke test drives the same-origin Nginx entry, so `--base-url` and `--origin` are both the frontend URL:

```bash
.venv/bin/python scripts/smoke_test.py \
  --base-url http://localhost:8080 \
  --redis-url redis://localhost:6379/0 \
  --origin http://localhost:8080
```

It requires the seeded demo accounts, creates and archives a fixture resource, and overwrites `artifacts/smoke.json`.

```bash
.venv/bin/python scripts/verify_bug_fixes.py \
  --base-url http://localhost:8080 --origin http://localhost:8080

DATABASE_URL='postgresql+psycopg://campushub:campushub-local@localhost:5432/campushub' \
  .venv/bin/python scripts/explain.py
```

Substitute your ports if they differ. `verify_bug_fixes.py` writes `artifacts/bug-review/deployed-check.json`; `explain.py` overwrites `artifacts/query-plans.json` and `docs/query-plan-report.md`.

### 9.5 Build outputs

- Backend image: `campushub-backend:local` (`python:3.12-slim`, runs as non-root).
- Frontend image: multi-stage build, output served from Nginx at `/usr/share/nginx/html`.
- Local frontend build output: `frontend/dist/` (gitignored).

---

## 10. Demo Data & Accounts

`python -m app.seed` defaults: `--days 60 --users 150 --resources 48 --seed 20261114`. Run it from `backend/` with the virtualenv, or through Compose:

```bash
cd backend
set -a; source ../.env; set +a
../.venv/bin/python -m app.seed

# or, with the stack running:
docker compose --profile demo run --rm seed
```

`make demo` already runs the seed once.

| Role | Email | Password |
|---|---|---|
| Student | `student@campus.edu` | `Student123!` |
| Administrator | `admin@campus.edu` | `Admin123!` |

Characteristics:

- Fixed random seed for reproducibility; re-running **does not** truncate tables or duplicate existing rows.
- 48 resources rotate through the three categories; roughly one in 23 starts in `maintenance`.
- Historical bookings are weighted by weekday/weekend, exam period, and resource popularity; intervals for the same resource never overlap.
- A few future `confirmed` bookings are created to demonstrate conflicts and waitlisting.
- The seed ends by calling `compute_daily_stats` to rebuild the projection.

> Demo accounts are intended only for the local synthetic-data environment.

---

## 11. Caveats & Known Boundaries

1. **A resource is the exclusive booking unit.** `capacity` only describes room headcount or equipment quantity; seats within one room are not booked in parallel.
2. **Timestamps must include a timezone.** The API requires ISO 8601 with an offset, and the database stores `timestamptz`. Agent-relative dates use `Asia/Shanghai`; the regular booking dialog displays browser-local time.
3. **Test database isolation.** Tests truncate tables and Redis db15; `TEST_DATABASE_URL` must end in `_test` or the suite refuses to run.
4. **Production key validation.** With `APP_ENV=production`, a `JWT_SECRET` shorter than 32 characters or equal to the built-in development value raises `RuntimeError` at startup. The `.env.example` placeholder is longer than 32 characters, so it passes — replace it manually.
5. **Redis is not the source of correctness.** If Redis fails, resource search falls back to PostgreSQL, lease locks are skipped, and notifications are recovered from the database; booking conflicts remain enforced by the PostgreSQL exclusion constraint.
6. **Degraded vs. failed health.** If the database is unavailable, `/api/health` returns `503`; if only Redis is down, it returns `200` with `status=degraded`.
7. **Two analytics cohorts.** The order summary uses `created_at` (including future bookings); historical charts use `start_at` (excluding future). The UI and the `period` field document both.
8. **Demo mode is intentionally narrow.** It recognizes only the documented command templates and is not open-ended language understanding. `llm` mode requires `OPENAI_API_KEY`.
9. **Compensation is not "undo".** Rollback keeps the original audit record and any notifications already sent; cancellation and waitlist withdrawal have no automatic reversal because they may have promoted a waiter.
10. **List limits.** Bookings and waitlist entries return the latest 500 records, notifications 200, and agent operations 100; the API exposes no pagination parameters.
11. **Seeding is non-destructive.** `seed` only fills gaps. Rebuilding the demo environment requires explicit volume handling (`docker compose down -v` deletes business data and is only for disposable environments).
12. **Session storage.** The token lives in `sessionStorage` and disappears when the tab closes; a `401` triggers a global logout event.
13. **CI scope.** The workflow covers backend lint/tests/coverage, frontend checks and build, and image builds; it does not deploy.
14. **Performance numbers describe a test environment.** The benchmarks and query plans come from synthetic data and test hardware on 2026-11-14 and do not represent production capacity.
15. **Port and origin are coupled.** If `WEB_PORT` changes, add the new origin to `CORS_ORIGINS`; otherwise WebSocket handshakes are rejected even though same-origin REST still works.
16. **Helper scripts write into the repository.** `benchmark.py` overwrites `artifacts/performance.json` and `docs/performance-report.md`; `smoke_test.py` overwrites `artifacts/smoke.json`; `explain.py` overwrites `artifacts/query-plans.json` and `docs/query-plan-report.md`; `export_openapi.py` overwrites `docs/openapi.json`.
17. **The first build needs network access.** Images download Python wheels and npm packages; expect several minutes, and longer on a slow connection.

---

## 12. Documentation & Measured Results

### 12.1 Design documents

The design documents and reports below are written in Chinese.

| Document | Contents |
|---|---|
| [Database design](docs/database-design.md) | ER diagram, constraints, indexes, transaction order, analytics definitions |
| [API reference](docs/api.md) | Auth, resources, bookings, waitlist, notifications, WebSocket, analytics, agent |
| [Agent design](docs/agent-design.md) | LangGraph flow, audit state machine, idempotency and compensation boundaries |
| [Deployment guide](docs/deployment.md) | Compose, local development, environment variables, backup/restore, troubleshooting |
| [Requirements matrix](docs/requirements.md) | Requirements, implementation locations, acceptance methods |
| [OpenAPI snapshot](docs/openapi.json) | 20 paths |

### 12.2 Measured results (`artifacts/`)

`artifacts/` keeps the raw output of each check for comparison and reproduction. Key results:

| Metric | Recorded value | Date |
|---|---|---|
| Backend tests | 45 passed, no failures or skips | 2026-11-18 |
| Backend line coverage | 95.11% (1,330 statements / 1,265 covered) | 2026-11-18 |
| Frontend tests | 23 passed in 4 test files | 2026-11-18 |
| 20 concurrent bookings for one slot | `{"201": 1, "409": 19}`, exactly one winner | 2026-11-14 |
| Warm cache, 100 requests | 100% hit rate, p95 5.105 ms, 274.722 req/s (serial) | 2026-11-14 |
| Cold cache, 10 requests | Mean 9.553 ms, p95 18.194 ms | 2026-11-14 |
| Compose services | api / frontend / postgres / redis / worker healthy, beat running | 2026-11-18 |
| Deployment smoke test | Booking → conflict → waitlist → cancel → promotion, WebSocket, agent, and all four jobs passed | 2026-11-18 |

Related reports: [test report](docs/test-report.md), [performance evaluation](docs/performance-report.md), [query plans](docs/query-plan-report.md), [bug-fix report](docs/bug-fix-report.md).

---

## 13. Scope & Limitations

The current version focuses on resource booking, waitlisting, notifications, and operations analytics. The following capabilities are out of scope or must be supplied by the deployment team:

| Item | Notes |
|---|---|
| License | No LICENSE file is provided; confirm licensing with the maintainers before use or distribution |
| Internationalization | UI and copy are Chinese only |
| Multi-campus / multi-tenant | A single resource pool; no tenant or campus isolation |
| Monitoring and alerting | Only `/api/health` and container logs; no Prometheus or equivalent integration |
| Data retention | Notifications and audit logs grow indefinitely; no archiving or cleanup job |
| List pagination | Bookings, waitlist entries, notifications, and operations use fixed limits with no pagination parameters |
| Production deployment | No complete TLS, domain, or reverse-proxy deployment checklist |
| Real LLM calls | Set `AGENT_MODE=llm` and provide `OPENAI_API_KEY` |
| Browser and accessibility | No compatibility matrix or accessibility audit report |



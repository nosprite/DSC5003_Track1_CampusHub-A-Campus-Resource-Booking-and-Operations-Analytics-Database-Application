# 数据库设计

## 实体关系

```mermaid
erDiagram
    USERS ||--o{ RESOURCES : owns
    USERS ||--o{ BOOKINGS : makes
    USERS ||--o{ WAITLIST : joins
    USERS ||--o{ NOTIFICATIONS : receives
    USERS ||--o{ AUDIT_LOGS : initiates
    RESOURCES ||--o{ BOOKINGS : reserved
    RESOURCES ||--o{ WAITLIST : requested
    RESOURCES ||--o{ DAILY_STATS : aggregated
    BOOKINGS ||--o| WAITLIST : promoted_into
    USERS {
        int id PK
        string email UK
        string name
        string password_hash
        string role
    }
    RESOURCES {
        int id PK
        int owner_id FK
        string name
        string kind
        string location
        int capacity
        string status
        int version
    }
    BOOKINGS {
        int id PK
        int user_id FK
        int resource_id FK
        timestamptz start_at
        timestamptz end_at
        string status
        string idempotency_key
        int version
    }
    WAITLIST {
        int id PK
        int user_id FK
        int resource_id FK
        int booking_id FK
        timestamptz start_at
        timestamptz end_at
        string status
        timestamptz created_at
    }
    NOTIFICATIONS {
        int id PK
        int user_id FK
        string event_key UK
        string kind
        json payload
        timestamptz read_at
        timestamptz delivered_at
    }
    DAILY_STATS {
        int id PK
        int resource_id FK
        date day
        int bookings_count
        int cancelled_count
        float booked_minutes
    }
    AUDIT_LOGS {
        int id PK
        int user_id FK
        string request_id UK
        string action
        string status
        json before_data
        json after_data
    }
```

通知自身兼任 durable outbox：`delivered_at IS NULL` 为待发布，不引入与通知内容重复的独立消息表。`schema_migrations` 保存已应用版本。

## 规范化和完整性

业务实体按 3NF 组织：资源位置、类型和容量只保存在资源表；预约只引用用户和资源；候补引用晋升得到的预约。统计表是明确的、可重算的汇总投影，审计表的 JSON 快照用于追踪操作，均不作为资源主数据。

| 表 | 完整性约束 |
|---|---|
| users | 主键；email 唯一非空；role 仅 student/admin |
| resources | owner 外键；kind/status 枚举 CHECK；capacity 1–500；version 正数 |
| bookings | user/resource 外键；end > start；状态 CHECK；(user_id,idempotency_key) 唯一；version 正数；confirmed 时段排斥约束 |
| waitlist | user/resource/booking 外键；end > start；状态 CHECK；waiting 状态的同用户同资源同时段部分唯一索引 |
| notifications | user 外键；event_key 唯一；内容和类型非空 |
| daily_stats | resource 外键；(resource_id,day) 唯一；计数和预约分钟数非负 |
| audit_logs | user 外键；request_id 唯一；保留输入、前后快照和执行状态 |

初始迁移使用事务级 advisory lock，创建 `btree_gist`、`pg_trgm` 扩展并创建表和索引。版本 1 为初始建库迁移；将来变更列或约束需新增显式 SQL 迁移，不能依赖 `create_all()` 自动修改已有表结构。

## 预约隔离与冲突处理

核心约束等价于：

```sql
EXCLUDE USING gist (
    resource_id WITH =,
    tstzrange(start_at, end_at, '[)') WITH &&
) WHERE (status = 'confirmed');
```

半开区间允许 14:00–15:00 与 15:00–16:00 相邻预约。资源为独占预约单位，capacity 不表示允许同时间重复预约。

写事务顺序：认证和参数校验 → 取得资源行 `FOR UPDATE` → 检查资源状态/乐观版本/幂等键 → 冲突检查 → 写预约及候补状态 → 写通知 → 提交。资源行锁串行化相同资源的写入；排斥约束抵御绕过服务层或竞态造成的重叠。Redis 锁仅用于减轻争用，不能替代 PostgreSQL。

预约取消和改期在同一资源事务内处理已释放时段的候补。候补按 `(created_at,id)` 排序，优先晋升能完整放入空闲区间的等待项；与新预约冲突的后续等待项保留。一次释放可能晋升多个互不重叠时段。改期冲突将整个事务回滚，原时段继续有效。`version` 不匹配返回 409，避免旧页面覆盖新状态。

## 索引策略

| 索引 | 用途 |
|---|---|
| resources(status,kind,id) | 资源列表的状态/类别过滤和分页 |
| GIN name/location/description + pg_trgm | 关键词 ILIKE 检索 |
| bookings(user_id,start_at) | 用户预约按时间查询 |
| bookings(resource_id,start_at) | 可用性、资源预约查询 |
| bookings(status,end_at) | 定时任务扫描结束预约 |
| GiST 排斥索引 | 同资源 confirmed 时间范围冲突 |
| waitlist(resource_id,status,created_at,id) | FIFO 候补流转 |
| notifications(user_id,created_at) | 个人通知查询 |
| notifications(delivered_at,id) | 未发布通知重试 |
| daily_stats(day) | 按日运营汇总 |
| audit_logs(user_id,created_at) | 用户 Agent 操作追溯 |

生产数据量上升后，用 `EXPLAIN (ANALYZE, BUFFERS)` 复核真实查询选择性与索引命中，避免仅凭索引存在就宣称提速。

## 缓存与统计口径

资源检索结果缓存以查询条件、分页及全局 generation 构成键，TTL 默认 60 秒；变更资源后 generation 增加，旧键自然过期。Redis 故障时回落到 PostgreSQL，仍能预约与检索；缓存失效失败时旧结果最多保留 TTL。可用性最终由数据库事务复核。

所有时间以 `timestamptz` 存储。所有已登录用户共享同一公开资源集合，因此缓存键不包含角色。普通预约弹窗按设备时区展示；Agent 查询卡片与相对日期按 Asia/Shanghai 展示/解析。

订单卡片（总量、有效量、取消量、取消率、预约时长）按最近 N 个 UTC 自然日的 `Booking.created_at` 统计，包含未来预约。有效量是该订单群中的非取消记录，包含已完成预约；总量、取消量及预约时长使用单条聚合 SQL 取得一致快照，取消后总量保留、有效量及时长减少。资源数与用户数为当前平台总数。

历史图表、DailyStat 与利用率按 UTC 预约开始日 `Booking.start_at` 分组，取消预约单独计数，预约分钟数为非取消记录的区间时长；未来时段不进入历史图表。跨日预约全部归入开始日，不能解读为按日精确占用率。`summary.utilization_rate` 定义为历史非取消预约小时数 / (当前 active 资源数 × 天数 × 24)，是全时开放假设下的预约利用率；它不等同于实测占用率，资源维护历史和开放时段未被建模。接口 `period` 明确两种统计口径。

管理员 WebSocket 每约 3 秒通过审计、通知表的最新主键检查持久变更，发送无个人资料的 `analytics_changed` 提示；前端重新查询实时聚合，另以 15 秒轮询、返回前台和手动刷新兜底。该机制不要求 Redis 在线，也不依赖定时 DailyStat 计算完成。

## 合成数据

种子命令固定随机种子，默认生成 48 项资源、150 名用户及约 60 日的历史预约，模拟类型差异、工作日/周末及热门资源分布。每资源历史时段保持非重叠，并生成取消记录和少量未来预约。通过 CLI 参数可调整规模；具体行数以种子输出与性能报告记录为准。

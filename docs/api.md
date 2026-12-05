# 接口说明

API 前缀 `/api`。准确字段、参数约束和响应模型以运行中的 `/openapi.json` 为准，交互文档 `/docs`。运行 `scripts/export_openapi.py` 可生成交付快照 `docs/openapi.json`。

## 认证

`POST /auth/register` 接收 `{email,name,password}`，仅创建 student；`POST /auth/login` 接收 `{email,password}`，返回 `{access_token,token_type,user}`。后续 HTTP 请求携带 `Authorization: Bearer <access_token>`。`GET /auth/me` 获取当前用户。

密码以带盐迭代哈希保存，JWT 有有效期。所有写操作校验登录身份；预约与候补归属不可通过请求体冒充。运营统计与资源状态变更要求 admin。

## 资源

| 方法 | 路径 | 行为 |
|---|---|---|
| GET | /resources?q=&kind=&page=&page_size= | 分页检索，响应 items/total/page/page_size |
| GET | /resources/{id} | 单项详情 |
| POST | /resources | 资源提交；name/kind/location/capacity/description |
| PATCH | /resources/{id} | 管理员修改资源；携带 version |
| POST | /resources/{id}/archive | 所有者或管理员归档；携带 version |
| GET | /resources/{id}/availability?start_at=&end_at= | 查询指定时间的冲突；提交预约时再次校验 |

kind 为 study_room / meeting_room / equipment；status 为 active / maintenance / archived。非 active 资源不能创建预约。存在未结束确认预约的资源不能归档或设为维护。

## 预约和候补

| 方法 | 路径 | 行为 |
|---|---|---|
| GET | /bookings | 当前用户预约数组 |
| POST | /bookings | 预约；resource_id/start_at/end_at/idempotency_key |
| PATCH | /bookings/{id} | 改期；start_at/end_at/version |
| POST | /bookings/{id}/cancel | 取消；version；原子处理候补晋升 |
| GET | /waitlist | 当前用户候补数组 |
| POST | /waitlist | 加入被占用时段候补；resource_id/start_at/end_at |
| DELETE | /waitlist/{id} | 撤回本人的候补 |

时间必须是带时区 ISO 8601，例如 `2026-11-15T14:00:00+08:00`。请求时段以当前服务时间为准，不能用过去时间。相同用户/幂等键/预约参数重复提交返回原结果；同幂等键不同参数返回冲突。400/422 表示参数或业务前置条件错误；401 未认证；403 无权；404 无目标；409 预约冲突或版本过期；503 依赖不可用。前端应显示错误并刷新版本，不能静默覆盖。

## 通知与统计

`GET /notifications` 返回本人通知；`PATCH /notifications/{id}/read` 标记本人通知为已读。通知记录保存在 PostgreSQL，可断线后重新拉取。

WebSocket `/api/ws` 建立连接后在 10 秒内发送第一帧 `{"token":"<access_token>"}`。服务端发送 `{"type":"connected"}`，随后发送 `{"type":"notification","notification":{...}}`，周期发送 heartbeat。管理员另外接收 `{"type":"analytics_changed"}`，通知其重新获取统计；约每 3 秒检查持久变更，不依赖 Redis 在线。事件不包含其他用户资料。客户端按通知 id 去重；重连后使用 HTTP 补取收件箱。token 不放在 URL。WebSocket 校验 Origin 和有效期。

`GET /analytics?days=30` 仅 admin，返回 summary、daily、by_kind、popular、hourly、period。summary 中订单总量、有效量、取消量、取消率与预约时长按最近 N 个 UTC 自然日的 `created_at` 统计，包含未来预约；有效量表示未取消订单（包含已完成），取消后总量保留，取消量增加，有效量和时长减少。开放资源与用户数为当前平台总数。daily/by_kind/popular/hourly 及利用率按最近 N 天的 `start_at` 统计历史使用，未来时段不进入历史图表；period 明确两种口径。前端监听管理员事件，并以 15 秒、返回前台、手动刷新作为补充。`GET /admin/cache-metrics` 返回 Redis 缓存 hits/misses/hit_rate/generation，计数为全局累计。

## Agent

- `POST /agent/chat`：`{message,request_id?}`，响应 reply/action/result/mode/operation_id/trace。request_id 相同且消息相同时重复调用返回已完成结果。
- `GET /agent/operations`：本人操作记录与前后快照。
- `POST /agent/operations/{id}/rollback`：补偿受支持的本人成功操作；需满足版本/状态/冲突检查。

示例：“搜索自习室”“查询我的预约”“预约资源#1 明天14:00-15:00”“改期预约#12 明天16:00-17:00”“取消预约#12”“候补资源#1 明天14:00-15:00”“提交资源 名称=共享相机 类型=设备 位置=图书馆 容量=1”。编号必须真实存在且对当前身份可操作；缺失关键字段不会猜测执行。

搜索直接返回可选择的资源卡片，选择后打开预约时段对话框，确认后以 Agent 指令提交并保留审计。支持双 ISO 时间，例如 `预约资源#1 2026-12-01T23:30:00+08:00 至 2026-12-02T00:30:00+08:00`，也兼容 UTC `Z` 和毫秒。预约查询的 reply 与卡片直接显示资源、地点、完整起止日期及状态，显示时区为 Asia/Shanghai。聊天后四个查询快捷按钮持续可用。

回滚是可审计的业务补偿：新预约→取消、改期→尝试恢复旧时段、提交资源→归档、候补→撤回。已发送通知和审计记录不会消失；取消可能触发候补晋升，因此不提供其自动逆转。目标已被其他请求修改或恢复时段冲突时返回 409。

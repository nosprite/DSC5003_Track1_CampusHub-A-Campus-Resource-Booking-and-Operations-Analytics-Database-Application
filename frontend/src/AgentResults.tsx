import { CalendarDays, MapPin, Users } from "lucide-react";
import type { Booking, Resource } from "./api";
import { kindLabels } from "./api";

const bookingStatuses: Record<string, string> = {
  confirmed: "预约成功",
  cancelled: "已取消",
  completed: "已结束",
};

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}

function isResource(value: unknown): value is Resource {
  return (
    isObject(value) &&
    typeof value.id === "number" &&
    typeof value.name === "string" &&
    typeof value.location === "string" &&
    typeof value.kind === "string" &&
    value.kind in kindLabels
  );
}

function isBooking(value: unknown): value is Booking {
  return (
    isObject(value) &&
    typeof value.id === "number" &&
    typeof value.start_at === "string" &&
    typeof value.end_at === "string" &&
    Number.isFinite(Date.parse(value.start_at)) &&
    Number.isFinite(Date.parse(value.end_at))
  );
}

export function agentDate(value: string) {
  return new Intl.DateTimeFormat("zh-CN", {
    timeZone: "Asia/Shanghai",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}

export function AgentResults({
  action,
  result,
  disabled,
  onSelect,
}: {
  action?: string;
  result: unknown;
  disabled: boolean;
  onSelect: (resource: Resource) => void;
}) {
  if (action === "search" && isObject(result) && Array.isArray(result.items)) {
    const resources = result.items.filter(isResource);
    return (
      <div className="agent-results" aria-label="资源搜索结果">
        {!resources.length && (
          <span>暂无匹配资源，可尝试其他类型或关键词。</span>
        )}
        {resources.map((resource) => (
          <article className="agent-result-card" key={resource.id}>
            <div className="agent-result-heading">
              <strong>{resource.name}</strong>
              <span className="tag small-tag">资源 #{resource.id}</span>
            </div>
            <span>{kindLabels[resource.kind]}</span>
            <span className="agent-result-detail">
              <MapPin size={13} /> {resource.location}
            </span>
            <span className="agent-result-detail">
              <Users size={13} /> 容量 {resource.capacity} 人 / 件
            </span>
            <button
              type="button"
              className="button secondary"
              disabled={disabled || resource.status !== "active"}
              onClick={() => onSelect(resource)}
            >
              {resource.status === "active"
                ? `选择预约 #${resource.id}`
                : "暂不可预约"}
            </button>
          </article>
        ))}
        {typeof result.total === "number" &&
          result.total > resources.length && (
            <span>
              当前展示 {resources.length} 项，共 {result.total}{" "}
              项；可输入关键词缩小范围。
            </span>
          )}
      </div>
    );
  }

  const bookings =
    action === "bookings" && Array.isArray(result)
      ? result.filter(isBooking)
      : ["book", "reschedule", "cancel"].includes(action || "") &&
          isBooking(result)
        ? [result]
        : null;
  if (!bookings) return null;
  return (
    <div className="agent-results" aria-label="预约详情">
      {!bookings.length && <span>暂无预约记录。</span>}
      {bookings.length > 0 && <span>预约时间（Asia/Shanghai）</span>}
      {bookings.map((booking) => (
        <article className="agent-result-card" key={booking.id}>
          <div className="agent-result-heading">
            <strong>
              {booking.resource_name ||
                booking.resource?.name ||
                `资源 #${booking.resource_id}`}
            </strong>
            <span className="tag small-tag">预约 #{booking.id}</span>
          </div>
          <span className="agent-result-detail">
            <MapPin size={13} />{" "}
            {booking.location || booking.resource?.location || "地点暂未提供"}
          </span>
          <span className="agent-result-detail">
            <CalendarDays size={13} />
            <span>
              <time dateTime={booking.start_at}>
                {agentDate(booking.start_at)}
              </time>
              <span> 至 </span>
              <time dateTime={booking.end_at}>{agentDate(booking.end_at)}</time>
            </span>
          </span>
          <span>状态：{bookingStatuses[booking.status] || booking.status}</span>
        </article>
      ))}
    </div>
  );
}

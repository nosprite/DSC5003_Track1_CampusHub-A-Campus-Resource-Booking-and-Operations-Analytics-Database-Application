import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  ArrowDownLeft,
  ArrowRight,
  Bell,
  BookOpen,
  CalendarDays,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock3,
  DoorOpen,
  GraduationCap,
  LayoutGrid,
  LogOut,
  MapPin,
  Menu,
  MessageSquare,
  Monitor,
  Plus,
  RefreshCw,
  Search,
  Send,
  Settings2,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Users,
  X,
} from "lucide-react";
import type { EChartsCoreOption } from "echarts/core";
import { AgentResults } from "./AgentResults";
const LazyChart = lazy(() => import("./Chart"));
function Chart(props: { option: EChartsCoreOption; label: string }) {
  return (
    <Suspense fallback={<div className="loading">正在准备图表…</div>}>
      <LazyChart {...props} />
    </Suspense>
  );
}
import {
  API_BASE,
  ApiError,
  dateInterval,
  formatDate,
  getToken,
  kindLabels,
  list,
  localInput,
  patch,
  post,
  request,
  setToken,
} from "./api";
import type {
  AgentReply,
  Analytics,
  Booking,
  Notification,
  Operation,
  Resource,
  ResourceKind,
  User,
  Waitlist,
} from "./api";

type Page = "discover" | "bookings" | "analytics" | "agent";
const pageNames: Record<Page, string> = {
  discover: "探索校园资源",
  bookings: "我的预约",
  analytics: "运营分析",
  agent: "智能助手",
};
const kindIcons = {
  study_room: BookOpen,
  meeting_room: Users,
  equipment: Monitor,
};
const statusLabels: Record<string, string> = {
  confirmed: "预约成功",
  cancelled: "已取消",
  completed: "已结束",
  waiting: "候补中",
  pending: "候补中",
  promoted: "已转为预约",
  expired: "已过期",
  withdrawn: "已撤回",
  active: "开放中",
  maintenance: "维护中",
  archived: "已下架",
};
function errorText(error: unknown) {
  return error instanceof Error ? error.message : "服务繁忙，请稍后重试。";
}
function tomorrow() {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  d.setHours(10, 0, 0, 0);
  return d;
}

export function Modal({
  title,
  children,
  onClose,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement;
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab") {
        const focusable = ref.current?.querySelectorAll<HTMLElement>(
          'button:not(:disabled), input, select, textarea, [tabindex="0"]',
        );
        if (!focusable?.length) return;
        const first = focusable[0],
          last = focusable[focusable.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", key);
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    ref.current
      ?.querySelector<HTMLElement>("button, input, textarea, select")
      ?.focus();
    return () => {
      document.removeEventListener("keydown", key);
      document.body.style.overflow = overflow;
      prev?.focus();
    };
  }, [onClose]);
  return (
    <div
      className="modal-backdrop"
      onMouseDown={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        ref={ref}
        tabIndex={-1}
        className="modal"
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <div className="modal-heading">
          <h2>{title}</h2>
          <button
            className="icon-button"
            onClick={onClose}
            aria-label="关闭对话框"
          >
            <X size={20} />
          </button>
        </div>
        {children}
      </div>
    </div>
  );
}
function ErrorNotice({ message }: { message: string }) {
  return message ? (
    <div className="error-notice" role="alert">
      {message}
    </div>
  ) : null;
}
function Empty({ title, text }: { title: string; text: string }) {
  return (
    <div className="empty">
      <CalendarDays size={32} />
      <h3>{title}</h3>
      <p>{text}</p>
    </div>
  );
}
function Loading() {
  return (
    <div className="loading" role="status">
      <span className="spinner" />
      正在加载校园资源…
    </div>
  );
}

export function Auth({ onLogin }: { onLogin: (user: User) => void }) {
  const [register, setRegister] = useState(false),
    [email, setEmail] = useState("student@campus.edu"),
    [password, setPassword] = useState("Student123!"),
    [name, setName] = useState(""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const r = await post<{ access_token: string; user: User }>(
        register ? "/auth/register" : "/auth/login",
        { email, password, ...(register ? { name } : {}) },
      );
      setToken(r.access_token);
      onLogin(r.user);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="auth-screen">
      <section className="auth-story">
        <div className="brand">
          <div className="brand-mark">
            <GraduationCap size={25} />
          </div>
          <span>
            Campus<span className="brand-thin">Hub</span>
          </span>
        </div>
        <div className="auth-copy">
          <span className="eyebrow">A BETTER CAMPUS, TOGETHER</span>
          <h1>
            让好资源，
            <br />
            遇见每一种可能。
          </h1>
          <p>
            一个空间、一件设备、一场好想法。
            <br />
            共享校园资源，让学习与协作自由发生。
          </p>
          <div className="auth-illustration">
            <div className="building">
              <i />
              <i />
              <i />
              <i />
              <i />
              <i />
            </div>
            <div className="tree tree-one" />
            <div className="tree tree-two" />
            <div className="building small-building">
              <i />
              <i />
              <i />
              <i />
            </div>
          </div>
        </div>
        <p className="auth-foot">CAMPUSHUB · 校园共享资源预约与运营分析平台</p>
      </section>
      <section className="auth-form-panel">
        <div className="auth-form">
          <span className="tag muted-tag">
            <ShieldCheck size={14} /> 校园统一资源服务
          </span>
          <h2>{register ? "开启你的共享校园" : "欢迎回到 CampusHub"}</h2>
          <p className="muted">
            {register
              ? "创建账户，发现触手可及的校园资源。"
              : "登录后，继续探索你的校园。"}
          </p>
          <form onSubmit={submit}>
            {register && (
              <label>
                姓名
                <input
                  required
                  minLength={1}
                  maxLength={80}
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  autoComplete="name"
                />
              </label>
            )}
            <label>
              校园邮箱
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                autoComplete="username"
              />
            </label>
            <label>
              密码
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                autoComplete={register ? "new-password" : "current-password"}
              />
            </label>
            <ErrorNotice message={error} />
            <button className="button primary full" disabled={busy}>
              {busy ? "正在连接…" : register ? "创建账户" : "登录平台"}
              <ArrowRight size={17} />
            </button>
          </form>
          <button
            className="text-button full"
            onClick={() => {
              setRegister(!register);
              setError("");
            }}
          >
            {register ? "已有账户？返回登录" : "首次使用？创建账户"}
          </button>
          <div className="demo-accounts">
            <span>本地演示账户</span>
            <div>
              <button
                onClick={() => {
                  setEmail("student@campus.edu");
                  setPassword("Student123!");
                  setRegister(false);
                }}
              >
                学生账户
              </button>
              <button
                onClick={() => {
                  setEmail("admin@campus.edu");
                  setPassword("Admin123!");
                  setRegister(false);
                }}
              >
                管理员账户
              </button>
            </div>
            <small>仅用于开发演示环境；首次部署需先初始化数据。</small>
          </div>
        </div>
      </section>
    </main>
  );
}

export default function App() {
  const [user, setUser] = useState<User | null>(null),
    [initializing, setInitializing] = useState(!!getToken()),
    [page, setPage] = useState<Page>("discover"),
    [mobileNav, setMobileNav] = useState(false),
    [noticeOpen, setNoticeOpen] = useState(false),
    [notifications, setNotifications] = useState<Notification[]>([]),
    [noticeError, setNoticeError] = useState(""),
    [toast, setToast] = useState(""),
    [refresh, setRefresh] = useState(0),
    [connected, setConnected] = useState(false);
  const notify = (message: string) => {
    setToast(message);
    setRefresh((v) => v + 1);
  };
  useEffect(() => {
    if (!getToken()) return;
    request<User>("/auth/me")
      .then(setUser)
      .catch(() => setToken(""))
      .finally(() => setInitializing(false));
  }, []);
  useEffect(() => {
    const clear = () => {
      setToken("");
      setUser(null);
      setPage("discover");
    };
    window.addEventListener("campushub:unauthorized", clear);
    return () => window.removeEventListener("campushub:unauthorized", clear);
  }, []);
  useEffect(() => {
    if (!toast) return;
    const timer = setTimeout(() => setToast(""), 5000);
    return () => clearTimeout(timer);
  }, [toast]);
  useEffect(() => {
    if (!user) return;
    let active = true;
    const load = () =>
      request<Notification[] | { items: Notification[] }>("/notifications")
        .then((r) => {
          if (active) {
            setNotifications(list(r));
            setNoticeError("");
          }
        })
        .catch((e) => {
          if (active) setNoticeError(errorText(e));
        });
    void load();
    const timer = setInterval(load, 30000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, [user, refresh]);
  useEffect(() => {
    if (!user) return;
    let disposed = false;
    let socket: WebSocket | undefined;
    let timer: ReturnType<typeof setTimeout>;
    let attempts = 0;
    function connect() {
      const base = new URL(API_BASE, window.location.origin);
      base.protocol = base.protocol === "https:" ? "wss:" : "ws:";
      base.pathname = `${base.pathname.replace(/\/$/, "")}/ws`;
      socket = new WebSocket(base);
      socket.onopen = () => {
        socket?.send(JSON.stringify({ token: getToken() }));
        attempts = 0;
      };
      socket.onmessage = (e) => {
        try {
          const data = JSON.parse(e.data);
          if (data.type === "connected") setConnected(true);
          if (data.type === "analytics_changed" && user?.role === "admin")
            setRefresh((v) => v + 1);
          if (data.type === "notification") {
            setNotifications((old) => [
              data.notification,
              ...old.filter((n) => n.id !== data.notification.id),
            ]);
            setRefresh((v) => v + 1);
          }
        } catch {
          /* 无法解析的消息不改变持久通知状态。 */
        }
      };
      socket.onclose = () => {
        setConnected(false);
        if (!disposed)
          timer = setTimeout(connect, Math.min(30000, 1000 * 2 ** attempts++));
      };
      socket.onerror = () => socket?.close();
    }
    connect();
    return () => {
      disposed = true;
      clearTimeout(timer);
      socket?.close();
      setConnected(false);
    };
  }, [user]);
  if (initializing)
    return (
      <div className="initializing">
        <Loading />
      </div>
    );
  if (!user) return <Auth onLogin={setUser} />;
  const unread = notifications.filter((n) => !n.read_at && !n.is_read).length;
  const nav = [
    { id: "discover" as Page, icon: LayoutGrid, label: "探索资源" },
    { id: "bookings" as Page, icon: CalendarDays, label: "我的预约" },
    { id: "agent" as Page, icon: Sparkles, label: "智能助手" },
    ...(user.role === "admin"
      ? [{ id: "analytics" as Page, icon: TrendingUp, label: "运营分析" }]
      : []),
  ];
  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? "mobile-open" : ""}`}>
        <a
          className="brand"
          href="#"
          onClick={(e) => {
            e.preventDefault();
            setPage("discover");
          }}
        >
          <div className="brand-mark">
            <GraduationCap size={25} />
          </div>
          <span>
            Campus<span className="brand-thin">Hub</span>
          </span>
        </a>
        <span className="sidebar-label">校园共享 · 让资源流动起来</span>
        <div className="workspace">
          <span className="workspace-symbol">C</span>
          <span>
            我的校园<strong>资源共享服务中心</strong>
          </span>
          <span className="workspace-dot" />
        </div>
        <span className="nav-label">工作空间</span>
        <nav>
          {nav.map(({ id, icon: Icon, label }) => (
            <button
              key={id}
              className={page === id ? "active" : ""}
              onClick={() => {
                setPage(id);
                setMobileNav(false);
              }}
            >
              <Icon size={19} />
              {label}
              {id === "agent" && <span className="new-badge">AI</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-tip">
          <div className="tip-icon">
            <Sparkles size={20} />
          </div>
          <h3>少一点寻找，多一点专注</h3>
          <p>
            告诉智能助手你的需求，
            <br />
            让下一次预约更简单。
          </p>
          <button
            onClick={() => {
              setPage("agent");
              setMobileNav(false);
            }}
          >
            试试智能助手 <ArrowRight size={15} />
          </button>
        </div>
        <div className="sidebar-user">
          <div className="avatar">{user.name.slice(0, 1)}</div>
          <div>
            <strong>{user.name}</strong>
            <span>{user.role === "admin" ? "校园管理员" : "校园用户"}</span>
          </div>
          <button
            title="退出登录"
            aria-label="退出登录"
            onClick={() => {
              setToken("");
              setUser(null);
              setPage("discover");
            }}
          >
            <LogOut size={17} />
          </button>
        </div>
      </aside>
      {mobileNav && (
        <div className="nav-scrim" onClick={() => setMobileNav(false)} />
      )}
      <div className="main-shell">
        <header className="topbar">
          <div className="breadcrumb">
            <button
              className="icon-button mobile-menu"
              aria-label="展开导航"
              onClick={() => setMobileNav(true)}
            >
              <Menu size={21} />
            </button>
            <span>工作空间</span>
            <ChevronRight size={14} />
            <strong>{pageNames[page]}</strong>
          </div>
          <div className="topbar-actions">
            <span className="live-status">
              <i className={connected ? "online" : ""} />
              {connected ? "实时通知已连接" : "通知定时同步"}
            </span>
            <button
              className="notification-button icon-button"
              aria-label={`通知中心，${unread}条未读`}
              onClick={() => setNoticeOpen(!noticeOpen)}
            >
              <Bell size={20} />
              {unread > 0 && <span>{unread > 99 ? "99+" : unread}</span>}
            </button>
            <div className="topbar-divider" />
            <div className="avatar small">{user.name.slice(0, 1)}</div>
          </div>
        </header>
        <main className="content">
          {page === "discover" && (
            <Discover
              user={user}
              refresh={refresh}
              notify={notify}
              onAgent={() => setPage("agent")}
            />
          )}{" "}
          {page === "bookings" && (
            <Bookings refresh={refresh} notify={notify} />
          )}{" "}
          {page === "analytics" && user.role === "admin" && (
            <AnalyticsPage refresh={refresh} />
          )}{" "}
          {page === "agent" && <Agent notify={notify} />}
        </main>
        <footer className="page-footer">
          <span>CampusHub · 共享每一份校园可能</span>
          <span>资源有序流转，校园高效协作</span>
        </footer>
      </div>
      {noticeOpen && (
        <section className="notification-panel" aria-label="通知中心">
          <div className="section-heading">
            <h3>
              通知中心 <span className="count-label">{unread} 条未读</span>
            </h3>
            <button
              className="icon-button"
              aria-label="关闭通知"
              onClick={() => setNoticeOpen(false)}
            >
              <X size={18} />
            </button>
          </div>
          <ErrorNotice message={noticeError} />
          <div className="notification-list">
            {notifications.length ? (
              notifications.map((n) => (
                <button
                  key={n.id}
                  className={`notification-item ${!n.read_at && !n.is_read ? "unread" : ""}`}
                  onClick={async () => {
                    try {
                      await patch(`/notifications/${n.id}/read`);
                      setNotifications((old) =>
                        old.map((v) =>
                          v.id === n.id
                            ? { ...v, read_at: new Date().toISOString() }
                            : v,
                        ),
                      );
                    } catch (e) {
                      setNoticeError(errorText(e));
                    }
                  }}
                >
                  <span className="notification-icon">
                    <Bell size={16} />
                  </span>
                  <span>
                    <strong>{n.title || "预约状态更新"}</strong>
                    <p>{n.message || n.body}</p>
                    <small>{formatDate(n.created_at)}</small>
                  </span>
                  {!n.read_at && !n.is_read && <i />}
                </button>
              ))
            ) : (
              <Empty
                title="暂时没有通知"
                text="预约与候补状态变化会在这里及时通知你。"
              />
            )}
          </div>
        </section>
      )}
      {toast && (
        <div className="toast" role="status">
          <CheckCircle2 size={19} />
          {toast}
          <button aria-label="关闭提示" onClick={() => setToast("")}>
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  );
}

function Discover({
  user,
  refresh,
  notify,
  onAgent,
}: {
  user: User;
  refresh: number;
  notify: (s: string) => void;
  onAgent: () => void;
}) {
  const [kind, setKind] = useState(""),
    [q, setQ] = useState(""),
    [query, setQuery] = useState(""),
    [page, setPage] = useState(1),
    [resources, setResources] = useState<Resource[]>([]),
    [total, setTotal] = useState(0),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [selected, setSelected] = useState<Resource | null>(null),
    [submitOpen, setSubmitOpen] = useState(false),
    [editingResource, setEditingResource] = useState<Resource | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => {
      setQuery(q);
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [q]);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    const params = new URLSearchParams({
      q: query,
      page: String(page),
      page_size: "9",
    });
    if (kind) params.set("kind", kind);
    request<{ items: Resource[]; total: number }>(`/resources?${params}`)
      .then((r) => {
        if (alive) {
          setResources(r.items);
          setTotal(r.total);
        }
      })
      .catch((e) => {
        if (alive) setError(errorText(e));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [kind, query, page, refresh]);
  const greeting =
    new Date().getHours() < 12
      ? "上午好"
      : new Date().getHours() < 18
        ? "下午好"
        : "晚上好";
  return (
    <>
      <div className="page-intro">
        <div>
          <span className="eyebrow">YOUR CAMPUS, CONNECTED</span>
          <h1>
            {greeting}，{user.name}
            <span className="hello-dot">.</span>
          </h1>
          <p>找到理想的空间与工具，让今天的好想法开始发生。</p>
        </div>
        <button
          className="button secondary"
          onClick={() => setSubmitOpen(true)}
        >
          <Plus size={17} />
          提交共享资源
        </button>
      </div>
      <section className="hero">
        <div className="hero-copy">
          <span className="hero-label">
            <span /> 为专注与协作，留一席之地
          </span>
          <h2>
            你的下一个灵感，
            <br />
            从这里开始。
          </h2>
          <p>
            自习空间、讨论会议、共享设备
            <br />
            校园好资源，随时为你就位。
          </p>
          <button onClick={onAgent}>
            告诉助手你的需求 <ArrowRight size={16} />
          </button>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="art-orbit orbit-one" />
          <div className="art-orbit orbit-two" />
          <div className="floating-tag tag-top">
            <CheckCircle2 size={15} /> 预约成功
          </div>
          <div className="art-room">
            <div className="art-window">
              <i />
              <i />
              <i />
              <i />
            </div>
            <div className="art-table" />
            <div className="art-chair chair-one" />
            <div className="art-chair chair-two" />
            <div className="art-plant">
              <i />
              <i />
              <i />
            </div>
            <div className="art-book" />
          </div>
          <div className="floating-tag tag-bottom">
            <Users size={15} /> 让协作自由发生
          </div>
          <div className="art-spark">✳</div>
        </div>
      </section>
      <section className="feature-strip">
        <div>
          <span className="feature-icon green">
            <BookOpen size={21} />
          </span>
          <span>
            <strong>静享专注时光</strong>
            <small>自在学习的理想角落</small>
          </span>
        </div>
        <div>
          <span className="feature-icon orange">
            <Users size={21} />
          </span>
          <span>
            <strong>让好想法碰撞</strong>
            <small>为讨论与协作预留空间</small>
          </span>
        </div>
        <div>
          <span className="feature-icon purple">
            <Monitor size={21} />
          </span>
          <span>
            <strong>为创造添点装备</strong>
            <small>实用设备，按需共享</small>
          </span>
        </div>
      </section>
      <section className="resource-section">
        <div className="section-heading">
          <div>
            <h2>
              发现校园好资源 <span className="count-label">{total} 项资源</span>
            </h2>
            <p>选择适合你的资源，轻松安排接下来的时间。</p>
          </div>
          <span className="updated-note">
            <RefreshCw size={13} /> 实时资源状态
          </span>
        </div>
        <div className="filters">
          <div className="filter-tabs" role="tablist" aria-label="资源类型">
            {[["", "全部资源"], ...Object.entries(kindLabels)].map(
              ([value, label]) => (
                <button
                  role="tab"
                  aria-selected={kind === value}
                  className={kind === value ? "selected" : ""}
                  key={value}
                  onClick={() => {
                    setKind(value);
                    setPage(1);
                  }}
                >
                  {label}
                </button>
              ),
            )}
          </div>
          <label className="search-field">
            <Search size={17} />
            <input
              value={q}
              placeholder="搜索名称、位置或关键词"
              aria-label="搜索资源"
              onChange={(e) => setQ(e.target.value)}
            />
            {q && (
              <button onClick={() => setQ("")} aria-label="清除搜索">
                <X size={14} />
              </button>
            )}
          </label>
        </div>
        <ErrorNotice message={error} />
        {loading ? (
          <Loading />
        ) : !resources.length ? (
          <Empty
            title={error ? "资源暂未加载" : "没有找到匹配资源"}
            text={
              error
                ? "请确认服务可用后刷新重试。"
                : "换一个关键词，或尝试其他资源类型。"
            }
          />
        ) : (
          <div className="resource-grid">
            {resources.map((r) => {
              const Icon = kindIcons[r.kind] || DoorOpen;
              return (
                <article className="resource-card" key={r.id}>
                  <div className={`resource-visual visual-${r.kind}`}>
                    <span className="visual-type">
                      <Icon size={14} />
                      {kindLabels[r.kind]}
                    </span>
                    <div className="room-visual" aria-hidden="true">
                      <div className="mini-window" />
                      <div className="mini-desk" />
                      <div className="mini-chair left" />
                      <div className="mini-chair right" />
                      {r.kind === "equipment" && (
                        <div className="mini-monitor" />
                      )}
                      {r.kind === "meeting_room" && (
                        <div className="mini-board" />
                      )}
                      <div className="mini-pot" />
                    </div>
                    <span
                      className={`resource-status ${r.status !== "active" ? "unavailable" : ""}`}
                    >
                      <i />
                      {statusLabels[r.status] || r.status}
                    </span>
                  </div>
                  <div className="resource-info">
                    <h3>{r.name}</h3>
                    <p className="resource-location">
                      <MapPin size={14} />
                      {r.location}
                    </p>
                    <p className="resource-description">
                      {r.description ||
                        "校园共享资源，为你的学习与协作提供支持。"}
                    </p>
                    <div className="card-footer">
                      <span>
                        <Users size={14} />
                        {r.capacity} 人
                        {r.kind === "equipment" ? "使用" : "容量"}
                      </span>
                      <button
                        className="reserve-button"
                        disabled={r.status !== "active"}
                        onClick={() => setSelected(r)}
                      >
                        立即预约 <ArrowRight size={15} />
                      </button>
                    </div>
                    {user.role === "admin" && (
                      <div className="admin-actions">
                        <button
                          className="admin-action"
                          onClick={() => setEditingResource(r)}
                        >
                          编辑资源
                        </button>
                        <button
                          className="admin-action"
                          onClick={async () => {
                            try {
                              await patch(`/resources/${r.id}`, {
                                status:
                                  r.status === "active"
                                    ? "maintenance"
                                    : "active",
                                version: r.version,
                              });
                              notify("资源状态已更新。");
                            } catch (e) {
                              setError(errorText(e));
                            }
                          }}
                        >
                          <Settings2 size={13} />
                          {r.status === "active" ? "设为维护" : "恢复开放"}
                        </button>
                        <button
                          className="admin-action"
                          onClick={async () => {
                            try {
                              await post(`/resources/${r.id}/archive`, {
                                version: r.version,
                              });
                              notify("资源已下架。");
                            } catch (e) {
                              setError(errorText(e));
                            }
                          }}
                        >
                          下架资源
                        </button>
                      </div>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
        {total > 9 && (
          <div className="pagination">
            <button
              className="button secondary"
              disabled={page === 1}
              onClick={() => setPage((v) => v - 1)}
            >
              <ChevronLeft size={15} />
              上一页
            </button>
            <span>
              第 {page} / {Math.ceil(total / 9)} 页
            </span>
            <button
              className="button secondary"
              disabled={page * 9 >= total}
              onClick={() => setPage((v) => v + 1)}
            >
              下一页
              <ChevronRight size={15} />
            </button>
          </div>
        )}
      </section>
      {selected && (
        <BookingModal
          resource={selected}
          onClose={() => setSelected(null)}
          notify={notify}
        />
      )}{" "}
      {submitOpen && (
        <ResourceModal onClose={() => setSubmitOpen(false)} notify={notify} />
      )}{" "}
      {editingResource && (
        <ResourceModal
          resource={editingResource}
          onClose={() => setEditingResource(null)}
          notify={notify}
        />
      )}
    </>
  );
}

export function BookingModal({
  resource,
  booking,
  onClose,
  notify,
  onSubmitBooking,
}: {
  resource: Resource;
  booking?: Booking;
  onClose: () => void;
  notify: (s: string) => void;
  onSubmitBooking?: (
    times: { start_at: string; end_at: string },
    waiting: boolean,
    requestId: string,
  ) => Promise<void>;
}) {
  const defaultStart = tomorrow();
  const [start, setStart] = useState(
      booking
        ? localInput(new Date(booking.start_at))
        : localInput(defaultStart),
    ),
    [end, setEnd] = useState(
      booking
        ? localInput(new Date(booking.end_at))
        : localInput(new Date(defaultStart.getTime() + 3600000)),
    ),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [conflict, setConflict] = useState(false),
    [availability, setAvailability] = useState<string>("");
  const key = useRef(crypto.randomUUID());
  const interaction = useRef({ busy: false, onClose });
  interaction.current.onClose = onClose;
  const guardedClose = useRef(() => {
    if (!interaction.current.busy) interaction.current.onClose();
  }).current;
  async function submit(e: FormEvent, waiting = false) {
    e.preventDefault();
    if (interaction.current.busy) return;
    interaction.current.busy = true;
    setBusy(true);
    setError("");
    try {
      const times = dateInterval(start, end);
      if (onSubmitBooking) await onSubmitBooking(times, waiting, key.current);
      else if (booking)
        await patch(`/bookings/${booking.id}`, {
          ...times,
          version: booking.version,
        });
      else
        await post(waiting ? "/waitlist" : "/bookings", {
          resource_id: resource.id,
          ...times,
          ...(!waiting ? { idempotency_key: key.current } : {}),
        });
      notify(
        waiting
          ? "已加入候补队列，有空位时会自动安排并通知你。"
          : booking
            ? "预约时间已更新。"
            : "预约成功！安排已加入「我的预约」。",
      );
      onClose();
    } catch (e) {
      setError(errorText(e));
      if (e instanceof ApiError && e.status > 0) {
        key.current = crypto.randomUUID();
        if (e.status === 409 && !booking) setConflict(true);
      }
    } finally {
      interaction.current.busy = false;
      setBusy(false);
    }
  }
  async function checkAvailability() {
    if (interaction.current.busy) return;
    interaction.current.busy = true;
    setBusy(true);
    setError("");
    try {
      const times = dateInterval(start, end);
      const result = await request<{
        available?: boolean;
        conflicts?: unknown[];
        bookings?: unknown[];
      }>(
        `/resources/${resource.id}/availability?${new URLSearchParams(times)}`,
      );
      const available =
        result.available ?? !(result.conflicts || result.bookings || []).length;
      setAvailability(
        available
          ? "此时间段当前可预约，最终以提交时的结果为准。"
          : "此时段已有预约，可选择其他时间或提交后加入候补。",
      );
    } catch (e) {
      setError(errorText(e));
    } finally {
      interaction.current.busy = false;
      setBusy(false);
    }
  }
  return (
    <Modal
      title={booking ? "调整预约时间" : "预约校园资源"}
      onClose={guardedClose}
    >
      <div className="selected-resource">
        <span className="feature-icon green">
          <DoorOpen size={23} />
        </span>
        <div>
          <h3>{resource.name}</h3>
          <p>
            <MapPin size={13} />
            {resource.location}
          </p>
        </div>
      </div>
      <form onSubmit={submit}>
        <label>
          开始时间
          <input
            type="datetime-local"
            required
            disabled={busy}
            value={start}
            min={localInput()}
            onChange={(e) => {
              setStart(e.target.value);
              setConflict(false);
              setAvailability("");
              key.current = crypto.randomUUID();
            }}
          />
        </label>
        <label>
          结束时间
          <input
            type="datetime-local"
            required
            disabled={busy}
            value={end}
            min={start}
            onChange={(e) => {
              setEnd(e.target.value);
              setConflict(false);
              setAvailability("");
              key.current = crypto.randomUUID();
            }}
          />
        </label>
        <div className="info-note">
          <Clock3 size={16} />
          预约时间以当前设备时区显示。开始与结束时间相接不会冲突。
        </div>
        <button
          type="button"
          className="text-button"
          disabled={busy}
          onClick={checkAvailability}
        >
          查看当前时段可用性
        </button>
        {availability && <div className="info-note">{availability}</div>}
        <ErrorNotice message={error} />
        {conflict && (
          <button
            type="button"
            className="button secondary full"
            disabled={busy}
            onClick={(e) => void submit(e, true)}
          >
            加入此时段候补队列
          </button>
        )}
        <div className="modal-actions">
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={guardedClose}
          >
            暂不预约
          </button>
          <button className="button primary" disabled={busy}>
            {busy ? "正在提交…" : booking ? "保存改期" : "确认预约"}
            <ArrowRight size={16} />
          </button>
        </div>
      </form>
    </Modal>
  );
}

function ResourceModal({
  resource,
  onClose,
  notify,
}: {
  resource?: Resource;
  onClose: () => void;
  notify: (s: string) => void;
}) {
  const [name, setName] = useState(resource?.name || ""),
    [kind, setKind] = useState<ResourceKind>(resource?.kind || "study_room"),
    [location, setLocation] = useState(resource?.location || ""),
    [capacity, setCapacity] = useState(resource?.capacity || 1),
    [description, setDescription] = useState(resource?.description || ""),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = { name, kind, location, capacity, description };
      if (resource)
        await patch(`/resources/${resource.id}`, {
          ...data,
          version: resource.version,
        });
      else await post("/resources", data);
      notify(resource ? "资源信息已更新。" : "共享资源提交成功。");
      onClose();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal title={resource ? "编辑资源信息" : "提交共享资源"} onClose={onClose}>
      <p className="muted">让校园里的好空间与工具被更多人发现。</p>
      <form onSubmit={submit}>
        <label>
          资源名称
          <input
            required
            maxLength={120}
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="例如：图书馆 · 静心自习室"
          />
        </label>
        <div className="form-row">
          <label>
            资源类型
            <select
              value={kind}
              onChange={(e) => setKind(e.target.value as ResourceKind)}
            >
              {Object.entries(kindLabels).map(([v, l]) => (
                <option key={v} value={v}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <label>
            可容纳人数
            <input
              type="number"
              min={1}
              max={500}
              required
              value={capacity}
              onChange={(e) => setCapacity(Number(e.target.value))}
            />
          </label>
        </div>
        <label>
          具体位置
          <input
            required
            maxLength={160}
            value={location}
            onChange={(e) => setLocation(e.target.value)}
            placeholder="校区、楼宇与房间号"
          />
        </label>
        <label>
          资源介绍
          <textarea
            maxLength={2000}
            value={description}
            rows={3}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="介绍配置、适用场景与使用注意事项"
          />
        </label>
        <ErrorNotice message={error} />
        <div className="modal-actions">
          <button type="button" className="button secondary" onClick={onClose}>
            取消
          </button>
          <button className="button primary" disabled={busy}>
            {busy ? "正在提交…" : resource ? "保存修改" : "提交资源"}
            <Plus size={16} />
          </button>
        </div>
      </form>
    </Modal>
  );
}

function Bookings({
  refresh,
  notify,
}: {
  refresh: number;
  notify: (s: string) => void;
}) {
  const [bookings, setBookings] = useState<Booking[]>([]),
    [waitlist, setWaitlist] = useState<Waitlist[]>([]),
    [loading, setLoading] = useState(true),
    [error, setError] = useState(""),
    [tab, setTab] = useState("upcoming"),
    [editing, setEditing] = useState<Booking | null>(null),
    [cancel, setCancel] = useState<Booking | null>(null),
    [busy, setBusy] = useState(false),
    [actionError, setActionError] = useState("");
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    Promise.all([
      request<Booking[] | { items: Booking[] }>("/bookings"),
      request<Waitlist[] | { items: Waitlist[] }>("/waitlist"),
    ])
      .then(([b, w]) => {
        if (alive) {
          setBookings(list(b));
          setWaitlist(list(w));
        }
      })
      .catch((e) => {
        if (alive) setError(errorText(e));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [refresh]);
  const upcoming = bookings.filter(
    (b) => b.status === "confirmed" && new Date(b.end_at) > new Date(),
  );
  const shown =
    tab === "upcoming"
      ? upcoming
      : bookings.filter((b) => !upcoming.includes(b));
  async function cancelBooking() {
    if (!cancel) return;
    setBusy(true);
    setActionError("");
    try {
      await post(`/bookings/${cancel.id}/cancel`, { version: cancel.version });
      setCancel(null);
      notify("预约已取消，空出的时段将自动安排给候补用户。");
    } catch (e) {
      setActionError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-intro">
        <div>
          <span className="eyebrow">MAKE ROOM FOR YOUR PLANS</span>
          <h1>
            我的预约<span className="hello-dot">.</span>
          </h1>
          <p>每一次专注与相聚，都值得好好安排。</p>
        </div>
        <span className="tag">
          <CalendarDays size={15} />
          {upcoming.length} 项待赴约
        </span>
      </div>
      <div className="booking-layout">
        <section className="panel">
          <div className="filter-tabs booking-tabs">
            <button
              className={tab === "upcoming" ? "selected" : ""}
              onClick={() => setTab("upcoming")}
            >
              即将使用 <span>{upcoming.length}</span>
            </button>
            <button
              className={tab === "history" ? "selected" : ""}
              onClick={() => setTab("history")}
            >
              历史预约
            </button>
          </div>
          <ErrorNotice message={error} />
          {loading ? (
            <Loading />
          ) : !shown.length ? (
            <Empty
              title="这里暂时没有预约"
              text="在探索资源中选一个喜欢的空间，开始下一段校园时光。"
            />
          ) : (
            <div className="booking-list">
              {shown.map((b) => (
                <article className="booking-item" key={b.id}>
                  <div className="booking-date">
                    <strong>{new Date(b.start_at).getDate()}</strong>
                    <span>
                      {new Date(b.start_at).toLocaleDateString("zh-CN", {
                        month: "short",
                      })}
                    </span>
                  </div>
                  <div className="booking-detail">
                    <div>
                      <span
                        className={`tag small-tag ${b.status === "cancelled" ? "gray-tag" : ""}`}
                      >
                        {statusLabels[b.status] || b.status}
                      </span>
                      <small>预约 #{b.id}</small>
                    </div>
                    <h3>
                      {b.resource_name ||
                        b.resource?.name ||
                        `校园资源 #${b.resource_id}`}
                    </h3>
                    <p>
                      <Clock3 size={14} />
                      {formatDate(b.start_at)} — {formatDate(b.end_at)}
                    </p>
                  </div>
                  {tab === "upcoming" && (
                    <div className="booking-actions">
                      <button
                        className="button secondary small-button"
                        onClick={() => setEditing(b)}
                      >
                        调整时间
                      </button>
                      <button
                        className="text-button danger"
                        onClick={() => {
                          setCancel(b);
                          setActionError("");
                        }}
                      >
                        取消预约
                      </button>
                    </div>
                  )}
                </article>
              ))}
            </div>
          )}
        </section>
        <aside className="panel waitlist-panel">
          <div className="section-heading">
            <h3>
              <Clock3 size={18} /> 我的候补
            </h3>
            <span className="count-label">
              {
                waitlist.filter((w) =>
                  ["waiting", "pending"].includes(w.status),
                ).length
              }
            </span>
          </div>
          <p className="muted small-text">
            按加入顺序自动安排可用时段，状态变化会及时通知你。
          </p>
          {waitlist.length ? (
            waitlist.map((w) => (
              <article className="waitlist-item" key={w.id}>
                <div>
                  <h4>{w.resource_name || `校园资源 #${w.resource_id}`}</h4>
                  <span className="tag small-tag">
                    {statusLabels[w.status] || w.status}
                  </span>
                </div>
                <p>
                  {formatDate(w.start_at)}
                  <br />至 {formatDate(w.end_at)}
                </p>
                {["waiting", "pending"].includes(w.status) && (
                  <button
                    className="text-button"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await request(`/waitlist/${w.id}`, {
                          method: "DELETE",
                        });
                        notify("已撤回候补申请。");
                      } catch (e) {
                        setError(errorText(e));
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    撤回候补 <ArrowDownLeft size={13} />
                  </button>
                )}
              </article>
            ))
          ) : (
            <Empty
              title="没有候补申请"
              text="热门资源被约满时，你可以加入候补。"
            />
          )}
        </aside>
      </div>
      {editing && (
        <BookingModal
          resource={
            editing.resource || {
              id: editing.resource_id,
              name: editing.resource_name || `校园资源 #${editing.resource_id}`,
              location: "已预约校园资源",
              kind: editing.kind || "study_room",
              capacity: 1,
              description: "",
              status: "active",
              version: 1,
            }
          }
          booking={editing}
          onClose={() => setEditing(null)}
          notify={notify}
        />
      )}{" "}
      {cancel && (
        <Modal title="确认取消预约" onClose={() => setCancel(null)}>
          <p>
            取消后，这个时段将释放给其他校园用户。若已有候补，系统会自动安排。
          </p>
          <div className="info-note">
            {cancel.resource_name || `校园资源 #${cancel.resource_id}`} ·{" "}
            {formatDate(cancel.start_at)}
          </div>
          <ErrorNotice message={actionError} />
          <div className="modal-actions">
            <button
              className="button secondary"
              onClick={() => setCancel(null)}
            >
              保留预约
            </button>
            <button
              className="button danger-button"
              disabled={busy}
              onClick={cancelBooking}
            >
              {busy ? "取消中…" : "确认取消"}
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}

export function AnalyticsPage({ refresh }: { refresh: number }) {
  const [data, setData] = useState<Analytics | null>(null),
    [days, setDays] = useState("30"),
    [dataDays, setDataDays] = useState("30"),
    [error, setError] = useState(""),
    [loading, setLoading] = useState(true),
    [reload, setReload] = useState(0),
    [updatedAt, setUpdatedAt] = useState<Date | null>(null);
  useEffect(() => {
    const update = () => {
      if (document.visibilityState !== "hidden") setReload((v) => v + 1);
    };
    const timer = setInterval(update, 15000);
    window.addEventListener("focus", update);
    document.addEventListener("visibilitychange", update);
    return () => {
      clearInterval(timer);
      window.removeEventListener("focus", update);
      document.removeEventListener("visibilitychange", update);
    };
  }, []);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    request<Analytics>(`/analytics?days=${days}`)
      .then((d) => {
        if (alive) {
          setData(d);
          setDataDays(days);
          setUpdatedAt(new Date());
        }
      })
      .catch((e) => {
        if (alive) setError(errorText(e));
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [refresh, days, reload]);
  const options = useMemo(() => {
    if (!data) return null;
    const base = {
      color: ["#2e7363", "#d0a26a", "#8b8ab4"],
      tooltip: { trigger: "axis" },
      grid: { left: 45, right: 25, top: 25, bottom: 35 },
      xAxis: {
        type: "category",
        boundaryGap: false,
        axisLine: { lineStyle: { color: "#d9e2dc" } },
        axisLabel: { color: "#87928b" },
      },
      yAxis: {
        type: "value",
        minInterval: 1,
        splitLine: { lineStyle: { color: "#f0f2ed" } },
        axisLabel: { color: "#87928b" },
      },
    };
    const value = (v: Record<string, unknown>, keys: string[]) => {
      for (const k of keys) if (v[k] !== undefined) return v[k];
      return 0;
    };
    return {
      daily: {
        ...base,
        xAxis: {
          ...base.xAxis,
          data: data.daily.map((v) =>
            String(value(v, ["date", "day"])).slice(5),
          ),
        },
        series: [
          {
            type: "line",
            smooth: true,
            data: data.daily.map((v) =>
              value(v, ["count", "bookings", "booking_count", "total"]),
            ),
            areaStyle: { color: "#e5f0e9" },
            symbolSize: 6,
            lineStyle: { width: 3 },
          },
        ],
      },
      kind: {
        color: base.color,
        tooltip: { trigger: "item" },
        legend: { bottom: 5, textStyle: { color: "#6b7d73" } },
        series: [
          {
            type: "pie",
            radius: ["45%", "70%"],
            center: ["50%", "45%"],
            label: { show: false },
            data: data.by_kind.map((v) => ({
              name: kindLabels[String(v.kind) as ResourceKind] || v.kind,
              value: value(v, ["count", "bookings", "booking_count", "total"]),
            })),
          },
        ],
      },
      popular: {
        ...base,
        xAxis: { ...base.xAxis, type: "value", boundaryGap: [0, "5%"] },
        yAxis: {
          ...base.yAxis,
          type: "category",
          data: data.popular
            .slice(0, 6)
            .reverse()
            .map((v) => value(v, ["name", "resource_name"])),
        },
        grid: { ...base.grid, left: 150 },
        series: [
          {
            type: "bar",
            barWidth: 14,
            data: data.popular
              .slice(0, 6)
              .reverse()
              .map((v) =>
                value(v, ["count", "bookings", "booking_count", "total"]),
              ),
            itemStyle: { borderRadius: [0, 5, 5, 0] },
          },
        ],
      },
      hourly: {
        ...base,
        xAxis: {
          ...base.xAxis,
          boundaryGap: true,
          data: data.hourly.map((v) => `${v.hour}:00`),
        },
        series: [
          {
            type: "bar",
            barWidth: "45%",
            data: data.hourly.map((v) =>
              value(v, ["count", "bookings", "booking_count", "total"]),
            ),
            itemStyle: { borderRadius: [4, 4, 0, 0] },
          },
        ],
      },
    };
  }, [data]);
  const summaryLabels: Record<string, string> = {
    total_bookings: "预约总量",
    bookings: "预约总量",
    total_resources: "共享资源",
    resources: "共享资源",
    active_resources: "开放资源",
    total_users: "校园用户",
    users: "校园用户",
    confirmed_bookings: "有效预约",
    cancellations: "取消预约",
    cancelled_bookings: "取消预约",
    utilization_rate: "资源利用率",
    total_hours: "使用总时长",
    booked_hours: "预约总时长",
    waitlist_count: "候补申请",
    active_bookings: "有效预约",
    period_bookings: "周期预约量",
    cancellation_rate: "取消率",
  };
  return (
    <>
      <div className="page-intro">
        <div>
          <span className="eyebrow">INSIGHTS FOR A BETTER CAMPUS</span>
          <h1>
            每份共享，都有迹可循<span className="hello-dot">.</span>
          </h1>
          <p>洞察校园资源的使用节奏，为每一次运营决策提供依据。</p>
        </div>
        <label className="inline-select">
          <CalendarDays size={16} />
          <select
            aria-label="统计时间范围"
            value={days}
            onChange={(e) => setDays(e.target.value)}
          >
            <option value="7">最近 7 天</option>
            <option value="30">最近 30 天</option>
            <option value="90">最近 90 天</option>
          </select>
        </label>
        <button
          className="button secondary"
          disabled={loading}
          onClick={() => setReload((v) => v + 1)}
        >
          <RefreshCw size={16} />
          {loading ? "更新中…" : "刷新统计"}
        </button>
      </div>
      <ErrorNotice message={error} />
      <p className="muted small-text" role="status">
        自动同步预约变更，每 15 秒校验一次；
        {updatedAt
          ? `最近更新 ${updatedAt.toLocaleTimeString("zh-CN", { hour12: false })}`
          : "正在读取统计"}
      </p>
      {loading && !data ? (
        <Loading />
      ) : data && options ? (
        <>
          <div className="stat-grid">
            {Object.entries(data.summary)
              .slice(0, 8)
              .map(([k, v], i) => (
                <article className="stat-card" key={k}>
                  <span>{summaryLabels[k] || k}</span>
                  <div>
                    <strong>
                      {Number(k.includes("rate") ? v * 100 : v).toLocaleString(
                        "zh-CN",
                        { maximumFractionDigits: 2 },
                      )}
                      {k.includes("rate") ? "%" : ""}
                    </strong>
                    <span className={`stat-icon stat-${i % 3}`}>
                      <TrendingUp size={20} />
                    </span>
                  </div>
                  <small>
                    {k === "utilization_rate"
                      ? `使用范围：最近 ${dataDays} 天`
                      : k === "active_resources" || k === "total_users"
                        ? "当前平台总数"
                        : `最近 ${dataDays} 天创建的预约（含未来时段）`}
                  </small>
                </article>
              ))}
          </div>
          <div className="analytics-grid">
            <section className="panel">
              <div className="section-heading">
                <h3>预约使用趋势</h3>
                <span className="tag small-tag">预约量</span>
              </div>
              <Chart option={options.daily} label="每日预约量折线图" />
            </section>
            <section className="panel">
              <div className="section-heading">
                <h3>资源类型分布</h3>
                <span className="count-label">使用偏好</span>
              </div>
              <Chart option={options.kind} label="按资源类型统计预约量环形图" />
            </section>
            <section className="panel">
              <h3>热门资源排行</h3>
              <Chart option={options.popular} label="热门资源预约量条形图" />
            </section>
            <section className="panel">
              <h3>每日时段热度</h3>
              <Chart option={options.hourly} label="每小时预约量柱状图" />
            </section>
          </div>
          <p className="muted small-text">
            预约指标按最近 {dataDays}{" "}
            天的创建时间统计，包含未来预约；取消后总量保留，有效预约与预约总时长减少，取消量增加。
            图表和利用率按 UTC 预约开始日统计最近 {dataDays}{" "}
            天的使用情况，未来时段不计入历史趋势。
            跨日预约完整时长计入开始日；利用率为历史预约时长占资源总开放时长的比例，并非实测到场率。
          </p>
        </>
      ) : (
        <Empty
          title="暂时没有统计数据"
          text="预约开始流转后，这里会呈现资源使用情况。"
        />
      )}
    </>
  );
}

export function Agent({ notify }: { notify: (s: string) => void }) {
  const [message, setMessage] = useState(""),
    [messages, setMessages] = useState<
      {
        role: string;
        text: string;
        operation?: number;
        mode?: string;
        action?: string;
        result?: unknown;
      }[]
    >([]),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [operations, setOperations] = useState<Operation[]>([]),
    [pendingRollback, setPendingRollback] = useState<number | null>(null),
    [selectedResource, setSelectedResource] = useState<Resource | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  function loadOperations() {
    request<Operation[] | { items: Operation[] }>("/agent/operations")
      .then((v) => setOperations(list(v)))
      .catch((e) => setError(errorText(e)));
  }
  useEffect(() => {
    loadOperations();
  }, []);
  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);
  async function send(e: FormEvent) {
    e.preventDefault();
    if (!message.trim() || busy) return;
    const text = message.trim();
    await sendMessage(text).catch(() => undefined);
  }
  async function sendMessage(
    text: string,
    requestId: string = crypto.randomUUID(),
  ) {
    if (busy) throw new Error("助手正在处理上一条请求，请稍后重试。");
    setMessages((old) => [...old, { role: "user", text }]);
    setMessage("");
    setBusy(true);
    setError("");
    try {
      const r = await post<AgentReply>("/agent/chat", {
        message: text,
        request_id: requestId,
      });
      setMessages((old) => [
        ...old,
        {
          role: "assistant",
          text: r.reply,
          operation: r.operation_id,
          mode: r.mode,
          action: r.action,
          result: r.result,
        },
      ]);
      loadOperations();
      if (r.operation_id) notify("智能助手已完成操作，可在操作记录中查看。");
    } catch (e) {
      setError(errorText(e));
      setMessages((old) => [
        ...old,
        { role: "assistant", text: `本次操作未完成：${errorText(e)}` },
      ]);
      throw e;
    } finally {
      setBusy(false);
    }
  }
  async function rollback() {
    if (!pendingRollback) return;
    setBusy(true);
    setError("");
    try {
      await post(`/agent/operations/${pendingRollback}/rollback`);
      notify("已完成可校验的补偿操作，原始操作记录保留。");
      setPendingRollback(null);
      loadOperations();
    } catch (e) {
      setError(errorText(e));
      setPendingRollback(null);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="page-intro">
        <div>
          <span className="eyebrow">A LITTLE HELP, A LOT MORE POSSIBILITY</span>
          <h1>
            有需求，和助手聊聊<span className="hello-dot">.</span>
          </h1>
          <p>用自然语言搜索资源、管理预约。每一步操作都有记录。</p>
        </div>
        <span className="tag">
          <Sparkles size={14} /> Campus Assistant
        </span>
      </div>
      <div className="agent-layout">
        <section className="panel chat-panel">
          <div className="chat-top">
            <span className="agent-avatar">
              <Sparkles size={19} />
            </span>
            <div>
              <h3>校园资源助手</h3>
              <span>搜索 · 预约 · 查询 · 变更</span>
            </div>
          </div>
          <div className="chat-history" aria-live="polite">
            {messages.length === 0 && (
              <div className="agent-welcome">
                <span className="agent-welcome-icon">
                  <Sparkles size={31} />
                </span>
                <h2>你的校园计划，从一句话开始。</h2>
                <p>
                  我可以帮你搜索可用资源、查看预约，
                  <br />
                  也能在你提供完整信息后执行预约与变更。
                </p>
              </div>
            )}
            {messages.map((m, i) => (
              <div className={`chat-message ${m.role}`} key={i}>
                {m.role === "assistant" && (
                  <span className="agent-avatar">
                    <Sparkles size={16} />
                  </span>
                )}
                <div>
                  <p>{m.text}</p>
                  {m.role === "assistant" && (
                    <AgentResults
                      action={m.action}
                      result={m.result}
                      disabled={busy}
                      onSelect={setSelectedResource}
                    />
                  )}
                  {m.result !== undefined && (
                    <details>
                      <summary>查看结构化结果</summary>
                      <pre>{JSON.stringify(m.result, null, 2)}</pre>
                    </details>
                  )}
                  {m.operation && (
                    <span className="chat-meta">
                      操作 #{m.operation}
                      {m.mode ? ` · ${m.mode}` : ""}
                    </span>
                  )}
                </div>
              </div>
            ))}
            {busy && (
              <div className="chat-thinking">
                <span className="spinner" />
                助手正在处理…
              </div>
            )}
            <div ref={bottom} />
          </div>
          <div
            className="prompt-suggestions chat-shortcuts"
            aria-label="助手快捷操作"
          >
            {["搜索自习室", "查看我的预约", "搜索会议室", "搜索共享设备"].map(
              (prompt) => (
                <button
                  key={prompt}
                  type="button"
                  disabled={busy}
                  onClick={() =>
                    void sendMessage(prompt).catch(() => undefined)
                  }
                >
                  {prompt}
                  <ArrowRight size={14} />
                </button>
              ),
            )}
          </div>
          <ErrorNotice message={error} />
          <form className="chat-form" onSubmit={send}>
            <textarea
              aria-label="发送给智能助手的消息"
              value={message}
              onChange={(e) => setMessage(e.target.value)}
              placeholder="告诉我，你想找什么样的资源？"
              rows={2}
              maxLength={3000}
              onKeyDown={(e) => {
                if (
                  e.key === "Enter" &&
                  !e.shiftKey &&
                  !e.nativeEvent.isComposing
                ) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }}
            />
            <button
              className="button primary"
              aria-label="发送消息"
              disabled={busy || !message.trim()}
            >
              <Send size={19} />
            </button>
          </form>
          <p className="chat-hint">
            Enter 发送，Shift + Enter
            换行。时间与资源不明确时，请补充完整后操作。
          </p>
        </section>
        <aside className="agent-side">
          <section className="panel">
            <h3>
              <ShieldCheck size={18} /> 操作记录
            </h3>
            <p className="muted small-text">
              服务端校验身份、权限与冲突。补偿成功后仍保留审计记录。
            </p>
            {operations.length ? (
              operations.slice(0, 15).map((o) => (
                <div className="operation" key={o.id}>
                  <div>
                    <strong>
                      #{o.id} · {o.action || "业务操作"}
                    </strong>
                    <span className="tag small-tag">
                      {o.status === "rolled_back"
                        ? "已补偿"
                        : o.status === "succeeded"
                          ? "已完成"
                          : o.status === "failed"
                            ? "未成功"
                            : o.status || "已记录"}
                    </span>
                  </div>
                  {o.created_at && <small>{formatDate(o.created_at)}</small>}
                  {o.rollback_supported && (
                    <button
                      className="text-button"
                      disabled={busy}
                      onClick={() => setPendingRollback(o.id)}
                    >
                      尝试回滚 <ArrowDownLeft size={13} />
                    </button>
                  )}
                </div>
              ))
            ) : (
              <Empty
                title="还没有操作记录"
                text="执行预约等业务操作后可在这里追踪。"
              />
            )}
          </section>
          <section className="agent-note">
            <MessageSquare size={21} />
            <h4>说得具体，安排更轻松</h4>
            <p>
              建议包含资源编号、完整日期与时间，例如：
              <br />
              “预约资源#1 明天10:00-11:00”。
            </p>
            <span>实际执行结果以服务端校验为准。</span>
          </section>
        </aside>
      </div>
      {selectedResource && (
        <BookingModal
          resource={selectedResource}
          onClose={() => setSelectedResource(null)}
          notify={notify}
          onSubmitBooking={async (times, waiting, requestId) => {
            await sendMessage(
              `${waiting ? "候补" : "预约"}资源#${selectedResource.id} ${times.start_at} 至 ${times.end_at}`,
              `${requestId}-${waiting ? "waitlist" : "booking"}`,
            );
          }}
        />
      )}
      {pendingRollback && (
        <Modal
          title="确认补偿这次操作"
          onClose={() => setPendingRollback(null)}
        >
          <p>
            将请求服务端撤销操作 #{pendingRollback}{" "}
            的可恢复业务影响。如果已有后续变更、候补晋升或时间冲突，系统会拒绝回滚并保留现状。
          </p>
          <div className="info-note">
            <ShieldCheck size={17} />
            已经发出的通知与审计记录会保留。
          </div>
          <div className="modal-actions">
            <button
              className="button secondary"
              onClick={() => setPendingRollback(null)}
            >
              暂不操作
            </button>
            <button
              className="button primary"
              disabled={busy}
              onClick={rollback}
            >
              确认补偿
              <Check size={16} />
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}

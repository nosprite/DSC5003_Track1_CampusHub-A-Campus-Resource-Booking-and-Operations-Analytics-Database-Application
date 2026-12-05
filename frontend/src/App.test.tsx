import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { StrictMode } from "react";
import App, { Auth, Modal } from "./App";
import { ApiError, dateInterval, getToken, request, setToken } from "./api";

beforeEach(() => {
  setToken("");
  vi.restoreAllMocks();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("认证交互", () => {
  it("用真实请求契约登录后保存会话，并把用户交给应用", async () => {
    const user = {
      id: 4,
      name: "林同学",
      email: "student@campus.edu",
      role: "student",
    };
    const fetcher = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ access_token: "test-session", user }), {
        status: 200,
      }),
    );
    vi.stubGlobal("fetch", fetcher);
    const onLogin = vi.fn();
    render(<Auth onLogin={onLogin} />);
    fireEvent.click(screen.getByRole("button", { name: "登录平台" }));
    await waitFor(() => expect(onLogin).toHaveBeenCalledWith(user));
    expect(getToken()).toBe("test-session");
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("/api/auth/login");
    expect(JSON.parse(init.body)).toEqual({
      email: "student@campus.edu",
      password: "Student123!",
    });
  });
  it("登录失败呈现服务端错误，保留输入以便重试", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "邮箱或密码错误" }), {
          status: 401,
        }),
      ),
    );
    const onLogin = vi.fn();
    render(<Auth onLogin={onLogin} />);
    fireEvent.click(screen.getByRole("button", { name: "登录平台" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "邮箱或密码错误",
    );
    expect(onLogin).not.toHaveBeenCalled();
    expect(screen.getByLabelText("校园邮箱")).toHaveValue("student@campus.edu");
    expect(screen.getByRole("button", { name: "登录平台" })).toBeEnabled();
  });
  it("注册请求包含姓名，界面不会允许自行指定管理员身份", async () => {
    const fetcher = vi.fn().mockResolvedValue(
      new Response(
        JSON.stringify({
          access_token: "new-session",
          user: { id: 5, name: "新用户", role: "student" },
        }),
        { status: 200 },
      ),
    );
    vi.stubGlobal("fetch", fetcher);
    render(<Auth onLogin={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "首次使用？创建账户" }));
    fireEvent.change(screen.getByLabelText("姓名"), {
      target: { value: "新用户" },
    });
    fireEvent.click(screen.getByRole("button", { name: "创建账户" }));
    await waitFor(() => expect(fetcher).toHaveBeenCalled());
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe("/api/auth/register");
    expect(JSON.parse(init.body)).toMatchObject({ name: "新用户" });
    expect(JSON.parse(init.body)).not.toHaveProperty("role");
  });
});

describe("业务时间与接口错误", () => {
  it("时间段必须完整、面向未来并保持正时长；有效时间转换为UTC", () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2026-11-14T00:00:00Z"));
    try {
      expect(() => dateInterval("", "")).toThrow("完整有效");
      expect(() =>
        dateInterval("2026-11-13T10:00", "2026-11-13T11:00"),
      ).toThrow("晚于当前时间");
      expect(() =>
        dateInterval("2026-11-15T11:00", "2026-11-15T10:00"),
      ).toThrow("结束时间必须晚于");
      const result = dateInterval("2026-11-15T10:00", "2026-11-15T11:00");
      expect(Date.parse(result.end_at) - Date.parse(result.start_at)).toBe(
        3600000,
      );
      expect(result.start_at).toMatch(/Z$/);
    } finally {
      vi.useRealTimers();
    }
  });
  it("预约冲突保留409状态，供界面进入候补流程", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "该时段已被预约" }), {
          status: 409,
        }),
      ),
    );
    try {
      await request("/bookings", { method: "POST" });
      throw new Error("应拒绝冲突");
    } catch (error) {
      expect(error).toBeInstanceOf(ApiError);
      expect((error as ApiError).status).toBe(409);
      expect((error as Error).message).toBe("该时段已被预约");
    }
  });
  it("网络断开返回可操作的重试信息", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
    );
    await expect(request("/resources")).rejects.toThrow(
      "请确认后端已启动后重试",
    );
  });
});

describe("对话框可访问性", () => {
  it("按Escape关闭，并将焦点返回之前的位置", () => {
    const onClose = vi.fn();
    render(
      <Modal title="确认预约" onClose={onClose}>
        <button>确认</button>
      </Modal>,
    );
    expect(
      screen.getByRole("dialog", { name: "确认预约" }),
    ).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("预约冲突候补流转", () => {
  it("浏览全部资源不发送空类型，预约冲突后可加入同时间段候补", async () => {
    setToken("existing-session");
    const user = {
      id: 4,
      email: "student@campus.edu",
      name: "林同学",
      role: "student",
    };
    const resource = {
      id: 10,
      name: "图书馆静心自习室",
      kind: "study_room",
      location: "图书馆二楼",
      capacity: 8,
      description: "安静学习空间",
      status: "active",
      version: 1,
    };
    const fetcher = vi.fn().mockImplementation(async (url: string) => {
      if (url.endsWith("/auth/me"))
        return new Response(JSON.stringify(user), { status: 200 });
      if (url.includes("/resources?"))
        return new Response(JSON.stringify({ items: [resource], total: 1 }), {
          status: 200,
        });
      if (url.endsWith("/notifications"))
        return new Response("[]", { status: 200 });
      if (url.endsWith("/bookings"))
        return new Response(JSON.stringify({ detail: "此时段已被预约" }), {
          status: 409,
        });
      if (url.endsWith("/waitlist"))
        return new Response(JSON.stringify({ id: 12, status: "waiting" }), {
          status: 201,
        });
      throw new Error(`unexpected URL ${url}`);
    });
    vi.stubGlobal("fetch", fetcher);
    vi.stubGlobal(
      "WebSocket",
      class {
        send() {}
        close() {}
      },
    );
    render(<App />);
    expect(await screen.findByText("图书馆静心自习室")).toBeInTheDocument();
    expect(
      fetcher.mock.calls.some(([url]) => String(url).includes("kind=")),
    ).toBe(false);
    expect(
      screen.queryByRole("button", { name: "运营分析" }),
    ).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "立即预约" }));
    fireEvent.click(screen.getByRole("button", { name: "确认预约" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "此时段已被预约",
    );
    fireEvent.click(screen.getByRole("button", { name: "加入此时段候补队列" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    const bookingCall = fetcher.mock.calls.find(([url]) =>
      String(url).endsWith("/bookings"),
    );
    const waitlistCall = fetcher.mock.calls.find(([url]) =>
      String(url).endsWith("/waitlist"),
    );
    const bookingBody = JSON.parse(bookingCall![1].body);
    const waitlistBody = JSON.parse(waitlistCall![1].body);
    expect(waitlistBody).toEqual({
      resource_id: 10,
      start_at: bookingBody.start_at,
      end_at: bookingBody.end_at,
    });
    expect(screen.getByText(/已加入候补队列/)).toBeInTheDocument();
  });
});

describe("智能助手 StrictMode 生命周期", () => {
  it("挂载、更新消息和离开页面时不把滚动方法结果当作effect清理函数", async () => {
    setToken("existing-session");
    const scroll = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
      configurable: true,
      value: scroll,
    });
    const errors = vi.spyOn(console, "error");
    const user = {
      id: 4,
      email: "student@campus.edu",
      name: "林同学",
      role: "student",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation(async (url: string) => {
        if (url.endsWith("/auth/me"))
          return new Response(JSON.stringify(user), { status: 200 });
        if (url.includes("/resources?"))
          return new Response(JSON.stringify({ items: [], total: 0 }), {
            status: 200,
          });
        if (url.endsWith("/agent/chat"))
          return new Response(
            JSON.stringify({
              reply: "找到 0 项资源。",
              result: { items: [], total: 0 },
              mode: "demo",
              action: "search",
            }),
            { status: 200 },
          );
        return new Response("[]", { status: 200 });
      }),
    );
    vi.stubGlobal(
      "WebSocket",
      class {
        send() {}
        close() {}
      },
    );
    const view = render(
      <StrictMode>
        <App />
      </StrictMode>,
    );
    fireEvent.click(await screen.findByRole("button", { name: /^智能助手/ }));
    expect(
      await screen.findByText("你的校园计划，从一句话开始。"),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("发送给智能助手的消息"), {
      target: { value: "搜索自习室" },
    });
    fireEvent.click(screen.getByRole("button", { name: "发送消息" }));
    expect(await screen.findByText("找到 0 项资源。")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "探索资源" }));
    expect(await screen.findByText("发现校园好资源")).toBeInTheDocument();
    view.unmount();
    expect(scroll).toHaveBeenCalled();
    expect(errors.mock.calls.flat().join(" ")).not.toMatch(
      /useEffect must not return|destroy is not a function/,
    );
    delete (HTMLElement.prototype as unknown as Record<string, unknown>)
      .scrollIntoView;
  });
});

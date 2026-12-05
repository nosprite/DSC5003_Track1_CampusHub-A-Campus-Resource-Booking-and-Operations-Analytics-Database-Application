import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App, { AnalyticsPage } from "./App";
import { setToken } from "./api";
import type { Analytics } from "./api";

vi.mock("./Chart", () => ({
  default: ({ label }: { label: string }) => (
    <div role="img" aria-label={label} />
  ),
}));

function stats(total: number): Analytics {
  return {
    summary: { total_bookings: total, confirmed_bookings: total - 1 },
    daily: [],
    by_kind: [],
    popular: [],
    hourly: [],
  };
}

function response(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status });
}

function totalCard() {
  const card = screen.getByText("预约总量").closest("article");
  if (!card) throw new Error("未显示预约总量卡片");
  return within(card);
}

beforeEach(() => setToken(""));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  setToken("");
});

describe("运营分析持续更新", () => {
  it("手动与props刷新保留当前数据，切换范围失败后呈现错误并可重试", async () => {
    let finishRefresh: ((value: Response) => void) | undefined;
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(response(stats(3)))
      .mockImplementationOnce(
        () => new Promise<Response>((resolve) => (finishRefresh = resolve)),
      )
      .mockResolvedValueOnce(response(stats(5)))
      .mockResolvedValueOnce(response({ detail: "统计服务暂时不可用" }, 503))
      .mockResolvedValueOnce(response(stats(6)));
    vi.stubGlobal("fetch", fetcher);
    const view = render(<AnalyticsPage refresh={0} />);
    await screen.findByText("预约总量");
    expect(totalCard().getByText("3")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "刷新统计" }));
    expect(screen.getByRole("button", { name: "更新中…" })).toBeDisabled();
    expect(totalCard().getByText("3")).toBeVisible();
    await act(async () => finishRefresh?.(response(stats(4))));
    expect(totalCard().getByText("4")).toBeVisible();

    view.rerender(<AnalyticsPage refresh={1} />);
    await waitFor(() => expect(totalCard().getByText("5")).toBeVisible());
    fireEvent.change(screen.getByLabelText("统计时间范围"), {
      target: { value: "7" },
    });
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "统计服务暂时不可用",
    );
    expect(totalCard().getByText("5")).toBeVisible();
    expect(fetcher.mock.calls[3][0]).toBe("/api/analytics?days=7");
    expect(screen.getByLabelText("统计时间范围")).toHaveValue("7");
    expect(
      totalCard().getByText("最近 30 天创建的预约（含未来时段）"),
    ).toBeVisible();
    expect(screen.getByText(/预约指标按最近 30/)).toHaveTextContent(
      "预约开始日统计最近 30",
    );

    fireEvent.click(screen.getByRole("button", { name: "刷新统计" }));
    await waitFor(() => expect(totalCard().getByText("6")).toBeVisible());
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("最近更新");
    expect(
      totalCard().getByText("最近 7 天创建的预约（含未来时段）"),
    ).toBeVisible();
    expect(screen.getByText(/预约指标按最近 7/)).toHaveTextContent(
      "预约开始日统计最近 7",
    );
  });

  it("每15秒及返回前台时自动校验，后台暂停请求，卸载后停止监听", async () => {
    vi.useFakeTimers({ toFake: ["setInterval", "clearInterval"] });
    const visibility = vi
      .spyOn(document, "visibilityState", "get")
      .mockReturnValue("visible");
    const fetcher = vi.fn().mockResolvedValue(response(stats(3)));
    // Each response body is consumed only once, as in a real network response.
    fetcher.mockImplementation(async () => response(stats(3)));
    vi.stubGlobal("fetch", fetcher);
    const view = render(<AnalyticsPage refresh={0} />);
    await screen.findByText("预约总量");
    await act(async () => vi.advanceTimersByTime(14999));
    expect(fetcher).toHaveBeenCalledTimes(1);
    await act(async () => vi.advanceTimersByTime(1));
    expect(fetcher).toHaveBeenCalledTimes(2);

    visibility.mockReturnValue("hidden");
    await act(async () => {
      vi.advanceTimersByTime(15000);
      window.dispatchEvent(new Event("focus"));
    });
    expect(fetcher).toHaveBeenCalledTimes(2);
    visibility.mockReturnValue("visible");
    await act(async () =>
      document.dispatchEvent(new Event("visibilitychange")),
    );
    expect(fetcher).toHaveBeenCalledTimes(3);
    await act(async () => window.dispatchEvent(new Event("focus")));
    expect(fetcher).toHaveBeenCalledTimes(4);

    view.unmount();
    await act(async () => {
      vi.advanceTimersByTime(15000);
      window.dispatchEvent(new Event("focus"));
      document.dispatchEvent(new Event("visibilitychange"));
    });
    expect(fetcher).toHaveBeenCalledTimes(4);
  });
});

describe("跨用户预约统计变更消息", () => {
  it.each(["admin", "student"] as const)(
    "%s 收到 analytics_changed 时按权限处理刷新",
    async (role) => {
      setToken("existing-session");
      const user = { id: 4, name: "测试用户", email: "test@campus.edu", role };
      let analyticsCalls = 0;
      const fetcher = vi.fn().mockImplementation(async (url: string) => {
        if (url.endsWith("/auth/me")) return response(user);
        if (url.includes("/resources?"))
          return response({ items: [], total: 0 });
        if (url.endsWith("/notifications")) return response([]);
        if (url.includes("/analytics?"))
          return response(stats(++analyticsCalls));
        throw new Error(`unexpected URL ${url}`);
      });
      vi.stubGlobal("fetch", fetcher);
      const sockets: MockSocket[] = [];
      class MockSocket {
        onmessage?: (event: { data: string }) => void;
        send = vi.fn();
        close = vi.fn();
        constructor() {
          sockets.push(this);
        }
      }
      vi.stubGlobal("WebSocket", MockSocket);
      render(<App />);
      await screen.findByText("发现校园好资源");
      expect(sockets).toHaveLength(1);
      if (role === "admin") {
        fireEvent.click(screen.getByRole("button", { name: "运营分析" }));
        await screen.findByText("预约总量");
        expect(totalCard().getByText("1")).toBeVisible();
      } else {
        expect(
          screen.queryByRole("button", { name: "运营分析" }),
        ).not.toBeInTheDocument();
      }
      const before = fetcher.mock.calls.length;
      await act(async () =>
        sockets[0].onmessage?.({
          data: JSON.stringify({ type: "analytics_changed", revision: 12 }),
        }),
      );
      if (role === "admin") {
        await waitFor(() => expect(totalCard().getByText("2")).toBeVisible());
        expect(analyticsCalls).toBe(2);
      } else {
        expect(analyticsCalls).toBe(0);
        expect(fetcher).toHaveBeenCalledTimes(before);
      }
    },
  );
});

import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Agent } from "./App";
import { agentDate } from "./AgentResults";
import { localInput } from "./api";

const resource = {
  id: 10,
  name: "图书馆静心自习室",
  kind: "study_room",
  location: "图书馆三楼 301",
  capacity: 8,
  description: "安静学习空间",
  status: "active",
  version: 1,
};

function response(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status });
}

function futureTimes() {
  const start = new Date();
  start.setDate(start.getDate() + 2);
  start.setHours(23, 0, 0, 0);
  const end = new Date(start.getTime() + 2 * 3600000);
  return { start, end };
}

beforeEach(() => {
  vi.stubGlobal("fetch", vi.fn());
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    value: vi.fn(),
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  delete (HTMLElement.prototype as unknown as Record<string, unknown>)
    .scrollIntoView;
});

function mockChat(
  chat: (message: string, body: Record<string, string>) => Response,
) {
  const fetcher = vi
    .fn()
    .mockImplementation(async (url: string, init?: RequestInit) => {
      if (url.endsWith("/agent/operations")) return response([]);
      if (url.endsWith("/agent/chat")) {
        const body = JSON.parse(String(init?.body));
        return chat(body.message, body);
      }
      throw new Error(`unexpected URL ${url}`);
    });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}

describe("Agent 搜索选择与预约", () => {
  it("搜索结果直接显示资源，选择后先确认可编辑时段，再经Agent提交跨日预约", async () => {
    const { start, end } = futureTimes();
    const fetcher = mockChat((message) =>
      message === "搜索自习室"
        ? response({
            action: "search",
            reply: "找到 1 项资源。",
            result: { items: [resource], total: 1 },
          })
        : response({
            action: "book",
            reply: "预约已完成。",
            operation_id: 20,
            result: {
              id: 7,
              resource_id: resource.id,
              resource_name: resource.name,
              location: resource.location,
              start_at: start.toISOString(),
              end_at: end.toISOString(),
              status: "confirmed",
            },
          }),
    );
    render(<Agent notify={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "搜索自习室" }));
    const results = await screen.findByLabelText("资源搜索结果");
    expect(within(results).getByText(resource.name)).toBeVisible();
    expect(within(results).getByText(resource.location)).toBeVisible();
    fireEvent.click(
      within(results).getByRole("button", { name: "选择预约 #10" }),
    );
    const modal = screen.getByRole("dialog", { name: "预约校园资源" });
    expect(
      fetcher.mock.calls.filter(([url]) => url.endsWith("/agent/chat")),
    ).toHaveLength(1);
    fireEvent.change(within(modal).getByLabelText("开始时间"), {
      target: { value: localInput(start) },
    });
    fireEvent.change(within(modal).getByLabelText("结束时间"), {
      target: { value: localInput(end) },
    });
    fireEvent.click(within(modal).getByRole("button", { name: "确认预约" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    const chats = fetcher.mock.calls.filter(([url]) =>
      url.endsWith("/agent/chat"),
    );
    expect(chats).toHaveLength(2);
    expect(JSON.parse(chats[1][1].body)).toMatchObject({
      message: `预约资源#10 ${start.toISOString()} 至 ${end.toISOString()}`,
      request_id: expect.stringMatching(/-booking$/),
    });
    expect(screen.getByText("操作 #20")).toBeVisible();
    expect(screen.getByLabelText("预约详情")).toHaveTextContent("预约成功");
  });

  it("冲突时保留弹窗与时段，候补仍通过Agent提交且使用独立幂等编号", async () => {
    const { start, end } = futureTimes();
    const fetcher = mockChat((message) => {
      if (message === "搜索共享设备")
        return response({
          action: "search",
          reply: "找到设备。",
          result: { items: [{ ...resource, kind: "equipment" }], total: 1 },
        });
      if (message.startsWith("预约资源"))
        return response({ detail: "此时段已被预约" }, 409);
      return response({
        action: "waitlist",
        reply: "已加入候补。",
        operation_id: 21,
        result: { id: 1, status: "waiting" },
      });
    });
    render(<Agent notify={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "搜索共享设备" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "选择预约 #10" }),
    );
    const modal = screen.getByRole("dialog");
    fireEvent.change(within(modal).getByLabelText("开始时间"), {
      target: { value: localInput(start) },
    });
    fireEvent.change(within(modal).getByLabelText("结束时间"), {
      target: { value: localInput(end) },
    });
    fireEvent.click(within(modal).getByRole("button", { name: "确认预约" }));
    const waiting = await within(modal).findByRole("button", {
      name: "加入此时段候补队列",
    });
    expect(within(modal).getByRole("alert")).toHaveTextContent(
      "此时段已被预约",
    );
    fireEvent.click(waiting);
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    const writes = fetcher.mock.calls
      .filter(([url]) => url.endsWith("/agent/chat"))
      .slice(1)
      .map(([, init]) => JSON.parse(init.body));
    expect(writes[1].message).toBe(
      `候补资源#10 ${start.toISOString()} 至 ${end.toISOString()}`,
    );
    expect(writes[1].request_id).toMatch(/-waitlist$/);
    expect(writes[1].request_id).not.toBe(
      writes[0].request_id.replace(/-booking$/, "-waitlist"),
    );
    expect(screen.getByText("已加入候补。")).toBeVisible();
  });

  it("Agent冲突后的同时间重试及修改时间都使用新请求编号", async () => {
    const { start, end } = futureTimes();
    let attempts = 0;
    const fetcher = mockChat((message) => {
      if (message === "搜索自习室")
        return response({
          action: "search",
          reply: "找到资源。",
          result: { items: [resource], total: 1 },
        });
      if (++attempts < 3) return response({ detail: "此时段已被预约" }, 409);
      return response({
        action: "book",
        reply: "预约成功。",
        operation_id: 22,
      });
    });
    render(<Agent notify={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "搜索自习室" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "选择预约 #10" }),
    );
    const modal = screen.getByRole("dialog");
    fireEvent.click(within(modal).getByRole("button", { name: "确认预约" }));
    await within(modal).findByRole("alert");
    fireEvent.click(within(modal).getByRole("button", { name: "确认预约" }));
    await waitFor(() => expect(attempts).toBe(2));
    await waitFor(() =>
      expect(
        within(modal).getByRole("button", { name: "确认预约" }),
      ).toBeEnabled(),
    );
    fireEvent.change(within(modal).getByLabelText("开始时间"), {
      target: { value: localInput(start) },
    });
    fireEvent.change(within(modal).getByLabelText("结束时间"), {
      target: { value: localInput(end) },
    });
    expect(
      within(modal).queryByRole("button", { name: "加入此时段候补队列" }),
    ).not.toBeInTheDocument();
    fireEvent.click(within(modal).getByRole("button", { name: "确认预约" }));
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    const writes = fetcher.mock.calls
      .filter(([url]) => url.endsWith("/agent/chat"))
      .slice(1)
      .map(([, init]) => JSON.parse(init.body));
    expect(writes).toHaveLength(3);
    expect(writes[0].message).toBe(writes[1].message);
    expect(writes[2].message).toBe(
      `预约资源#10 ${start.toISOString()} 至 ${end.toISOString()}`,
    );
    expect(new Set(writes.map((body) => body.request_id)).size).toBe(3);
  });

  it("维护中的历史搜索结果不可预约", async () => {
    mockChat(() =>
      response({
        action: "search",
        reply: "找到资源。",
        result: { items: [{ ...resource, status: "maintenance" }], total: 1 },
      }),
    );
    render(<Agent notify={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "搜索自习室" }));
    expect(
      await screen.findByRole("button", { name: "暂不可预约" }),
    ).toBeDisabled();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});

describe("Agent 预约详情与持续快捷操作", () => {
  it("无需展开JSON即可看到每条预约的地点、完整日期时间及状态，聊天后保留快捷按钮", async () => {
    const { start, end } = futureTimes();
    mockChat(() =>
      response({
        action: "bookings",
        reply: "已查询到 2 条预约。",
        result: [
          {
            id: 1,
            resource_id: 10,
            resource_name: resource.name,
            location: resource.location,
            start_at: start.toISOString(),
            end_at: end.toISOString(),
            status: "confirmed",
          },
          {
            id: 2,
            resource_id: 11,
            resource_name: "共享相机",
            location: "活动中心 101",
            start_at: start.toISOString(),
            end_at: end.toISOString(),
            status: "cancelled",
          },
        ],
      }),
    );
    render(<Agent notify={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "查看我的预约" }));
    const details = await screen.findByLabelText("预约详情");
    expect(within(details).getByText(resource.location)).toBeVisible();
    expect(within(details).getByText("活动中心 101")).toBeVisible();
    expect(
      within(details).getAllByText(agentDate(start.toISOString())),
    ).toHaveLength(2);
    expect(
      within(details).getAllByText(agentDate(end.toISOString())),
    ).toHaveLength(2);
    expect(details).toHaveTextContent("状态：预约成功");
    expect(details).toHaveTextContent("状态：已取消");
    expect(details).toHaveTextContent("Asia/Shanghai");
    const shortcuts = screen.getByLabelText("助手快捷操作");
    expect(within(shortcuts).getAllByRole("button")).toHaveLength(4);
    within(shortcuts)
      .getAllByRole("button")
      .forEach((button) => expect(button).toBeEnabled());
  });

  it("查询无结果与失败后仍能使用快捷按钮继续操作", async () => {
    let calls = 0;
    mockChat(() =>
      ++calls === 1
        ? response({ detail: "暂时不可用，请重试" }, 503)
        : response({
            action: "search",
            reply: "找到 0 项资源。",
            result: { items: [], total: 0 },
          }),
    );
    render(<Agent notify={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: "搜索自习室" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "暂时不可用，请重试",
    );
    const button = screen.getByRole("button", { name: "搜索会议室" });
    expect(button).toBeEnabled();
    fireEvent.click(button);
    expect(await screen.findByLabelText("资源搜索结果")).toHaveTextContent(
      "暂无匹配资源",
    );
    expect(screen.getByRole("button", { name: "查看我的预约" })).toBeEnabled();
  });
});

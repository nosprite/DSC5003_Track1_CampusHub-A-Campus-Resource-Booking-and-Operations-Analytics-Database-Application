import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { BookingModal } from "./App";
import { localInput } from "./api";

const resource = {
  id: 10,
  name: "图书馆静心自习室",
  kind: "study_room" as const,
  location: "图书馆三楼 301",
  capacity: 8,
  description: "安静学习空间",
  status: "active",
  version: 1,
};

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("共享预约弹窗幂等重试", () => {
  it("明确的业务拒绝后重新生成编号，同一时间也能发起新尝试", async () => {
    const fetcher = vi
      .fn()
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ detail: "此时段已被预约" }), {
          status: 409,
        }),
      )
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: 1 }), { status: 201 }),
      );
    vi.stubGlobal("fetch", fetcher);
    const close = vi.fn();
    render(
      <BookingModal resource={resource} onClose={close} notify={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "确认预约" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "此时段已被预约",
    );
    fireEvent.click(screen.getByRole("button", { name: "确认预约" }));
    await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
    const bodies = fetcher.mock.calls.map(([, init]) => JSON.parse(init.body));
    expect(bodies[0].start_at).toBe(bodies[1].start_at);
    expect(bodies[0].end_at).toBe(bodies[1].end_at);
    expect(bodies[0].idempotency_key).not.toBe(bodies[1].idempotency_key);
  });

  it("传输失败重试保留编号以核对既有请求，修改时间则生成新编号", async () => {
    const fetcher = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(
        new Response(JSON.stringify({ id: 1 }), { status: 201 }),
      );
    vi.stubGlobal("fetch", fetcher);
    const close = vi.fn();
    render(
      <BookingModal resource={resource} onClose={close} notify={vi.fn()} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "确认预约" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "暂时无法连接服务",
    );
    fireEvent.click(screen.getByRole("button", { name: "确认预约" }));
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "确认预约" })).toBeEnabled(),
    );
    const changedEnd = new Date();
    changedEnd.setDate(changedEnd.getDate() + 2);
    changedEnd.setHours(11, 0, 0, 0);
    fireEvent.change(screen.getByLabelText("结束时间"), {
      target: { value: localInput(changedEnd) },
    });
    fireEvent.click(screen.getByRole("button", { name: "确认预约" }));
    await waitFor(() => expect(close).toHaveBeenCalledTimes(1));
    const bodies = fetcher.mock.calls.map(([, init]) => JSON.parse(init.body));
    expect(bodies[0].idempotency_key).toBe(bodies[1].idempotency_key);
    expect(bodies[2].idempotency_key).not.toBe(bodies[1].idempotency_key);
    expect(bodies[2].end_at).not.toBe(bodies[1].end_at);
  });

  it.each(["booking", "availability"] as const)(
    "%s请求期间锁定时间与所有关闭入口，完成后恢复交互",
    async (operation) => {
      let finish: ((response: Response) => void) | undefined;
      const fetcher = vi
        .fn()
        .mockImplementation(
          () => new Promise<Response>((resolve) => (finish = resolve)),
        );
      vi.stubGlobal("fetch", fetcher);
      const close = vi.fn();
      const view = render(
        <BookingModal resource={resource} onClose={close} notify={vi.fn()} />,
      );
      const start = screen.getByLabelText("开始时间");
      const end = screen.getByLabelText("结束时间");
      const startValue = (start as HTMLInputElement).value;
      const endValue = (end as HTMLInputElement).value;
      fireEvent.click(
        screen.getByRole("button", {
          name: operation === "booking" ? "确认预约" : "查看当前时段可用性",
        }),
      );
      expect(start).toBeDisabled();
      expect(end).toBeDisabled();
      expect(screen.getByRole("button", { name: "暂不预约" })).toBeDisabled();
      fireEvent.click(screen.getByRole("button", { name: "暂不预约" }));
      fireEvent.click(screen.getByRole("button", { name: "关闭对话框" }));
      fireEvent.keyDown(document, { key: "Escape" });
      const backdrop = view.container.querySelector(".modal-backdrop");
      if (!backdrop) throw new Error("未显示预约对话框背景");
      fireEvent.mouseDown(backdrop);
      expect(close).not.toHaveBeenCalled();
      expect(start).toHaveValue(startValue);
      expect(end).toHaveValue(endValue);
      expect(fetcher).toHaveBeenCalledTimes(1);

      await act(async () =>
        finish?.(
          operation === "booking"
            ? new Response(JSON.stringify({ detail: "此时段已被预约" }), {
                status: 409,
              })
            : new Response(JSON.stringify({ available: true }), {
                status: 200,
              }),
        ),
      );
      expect(start).toBeEnabled();
      expect(end).toBeEnabled();
      expect(screen.getByRole("button", { name: "暂不预约" })).toBeEnabled();
      fireEvent.keyDown(document, { key: "Escape" });
      expect(close).toHaveBeenCalledTimes(1);
    },
  );
});

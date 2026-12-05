import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { OrderDetail, RunDetail } from "../api/types";
import { OrderDetailPage } from "./OrderDetailPage";
import { ProductionPage } from "./ProductionPage";
import { RunPage } from "./RunPage";

let perms: string[] = ["production:read", "production:log"];
vi.mock("../auth/AuthContext", () => ({ useCan: (code: string) => perms.includes(code), useAuth: () => ({ user: null }) }));

interface Call { url: string; method: string; body: any; query: URLSearchParams }
function mockApi(routes: Record<string, (call: Call) => { status: number; body: unknown }>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const [path, qs] = String(input).replace("/api/v1", "").split("?");
      const call: Call = { url: path, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined, query: new URLSearchParams(qs ?? "") };
      calls.push(call);
      const h = routes[`${call.method} ${path}`];
      const r = h ? h(call) : { status: 404, body: { code: "not_found", message: "پیدا نشد" } };
      return Promise.resolve(new Response(JSON.stringify(r.body), { status: r.status, headers: { "Content-Type": "application/json" } }));
    }),
  );
  return calls;
}
beforeEach(() => { perms = ["production:read", "production:log"]; });
afterEach(() => vi.unstubAllGlobals());

const st = (code: string, name: string, input: number, good: number, defective = 0, scrap = 0) => ({
  code, name, input, good, defective, scrap, wip: input - good - defective - scrap,
  waste_rate: input ? Math.round(((defective + scrap) / input) * 10000) / 10000 : null,
});
const run = (over: Partial<RunDetail> = {}): RunDetail => ({
  id: 7, order_id: 12, customer_name: "علی رضایی", order_status: "in_production", status: "in_progress",
  created_at: "2026-12-04T08:00:00Z", ordered_qty: 14,
  stages: [st("cutting", "برش", 14, 12, 1, 1), st("sewing", "دوخت", 12, 0), st("ironing", "اتو", 0, 0), st("packaging", "بسته‌بندی", 0, 0), st("qc", "کنترل کیفیت", 0, 0)],
  outstanding_defects: 1, accepted_qty: 0, rejected_qty: 0, final_good: 0, waste_rate: 0.1429, pending_decision: false,
  checks: [], logs: [{ id: 1, step_code: "cutting", step_name: "برش", good: 12, defective: 1, scrap: 1, operator_name: "ali", at: "2026-12-04T09:00:00Z" }],
  actions: ["log"], ...over,
});
const renderRun = () => render(<MemoryRouter initialEntries={["/production/7"]}><Routes><Route path="/production/:id" element={<RunPage />} /></Routes></MemoryRouter>);
const atQc = (over: Partial<RunDetail> = {}) =>
  run({ status: "qc", order_status: "qc", stages: [st("cutting", "برش", 14, 14), st("sewing", "دوخت", 14, 14), st("ironing", "اتو", 14, 14), st("packaging", "بسته‌بندی", 14, 14), st("qc", "کنترل کیفیت", 14, 0)], outstanding_defects: 0, actions: ["qc"], ...over });

describe("صفحهٔ تولید (کارگاه)", () => {
  it("مراحل را با ورودی و مانده نشان می‌دهد و فقط مرحلهٔ دارای ورودی دکمهٔ ثبت دارد", async () => {
    mockApi({ "GET /runs/7": () => ({ status: 200, body: run() }) });
    renderRun();
    expect(await screen.findByText("تولید سفارش ۱۲")).toBeInTheDocument();
    expect(screen.getByText("نرخ ضایعات: ۱۴٫۳٪")).toBeInTheDocument();                 // برش: (۱+۱) ÷ ۱۴
    expect(screen.getAllByRole("button", { name: "ثبت نتیجه" })).toHaveLength(1);       // فقط دوخت (مانده ۱۲)؛ برش مانده ندارد
  });

  it("ثبت نتیجه: مجموع بیشتر از ورودی رد می‌شود و با «همهٔ باقی‌مانده سالم» ارسال می‌شود", async () => {
    const calls = mockApi({
      "GET /runs/7": () => ({ status: 200, body: run() }),
      "POST /runs/7/log": () => ({ status: 200, body: run({ stages: [st("cutting", "برش", 14, 12, 1, 1), st("sewing", "دوخت", 12, 12), st("ironing", "اتو", 12, 0), st("packaging", "بسته‌بندی", 0, 0), st("qc", "کنترل کیفیت", 0, 0)] }) }),
    });
    renderRun();
    await userEvent.click(await screen.findByRole("button", { name: "ثبت نتیجه" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.type(within(dlg).getByLabelText("سالم"), "۸");
    await userEvent.type(within(dlg).getByLabelText("معیوب"), "۵");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت" }));
    expect(await within(dlg).findByText(/از ورودیِ باقی‌ماندهٔ این مرحله \(۱۲\) بیشتر است/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.click(within(dlg).getByRole("button", { name: "همهٔ باقی‌مانده سالم" }));
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ step_code: "sewing", good: 12, defective: 0, scrap: 0 }));
    expect(await screen.findByText(/نتیجهٔ مرحلهٔ «دوخت» ثبت شد/)).toBeInTheDocument();
  });

  it("ثبت خالی رد می‌شود و خطای سرور فارسی نمایش داده می‌شود", async () => {
    mockApi({
      "GET /runs/7": () => ({ status: 200, body: run() }),
      "POST /runs/7/log": () => ({ status: 422, body: { code: "exceeds_input", message: "مجموع از ورودی بیشتر است." } }),
    });
    renderRun();
    await userEvent.click(await screen.findByRole("button", { name: "ثبت نتیجه" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت" }));
    expect(await within(dlg).findByText("حداقل یکی از مقدارها را وارد کنید.")).toBeInTheDocument();
    await userEvent.type(within(dlg).getByLabelText("سالم"), "۱");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت" }));
    expect(await within(dlg).findByText("مجموع از ورودی بیشتر است.")).toBeInTheDocument();
  });

  it("بدون عملیات مجاز هیچ دکمهٔ ثبتی نیست", async () => {
    mockApi({ "GET /runs/7": () => ({ status: 200, body: run({ actions: [] }) }) });
    renderRun();
    await screen.findByText("تولید سفارش ۱۲");
    expect(screen.queryByRole("button", { name: "ثبت نتیجه" })).toBeNull();
  });
});

describe("کنترل کیفیت و تصمیم", () => {
  it("قبول با تأیید ارسال می‌شود", async () => {
    const calls = mockApi({
      "GET /runs/7": () => ({ status: 200, body: atQc() }),
      "POST /runs/7/qc": () => ({ status: 200, body: atQc({ status: "completed", order_status: "ready", actions: [], final_good: 14 }) }),
    });
    renderRun();
    await userEvent.click(await screen.findByRole("button", { name: "قبول" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "قبول" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ result: "pass" }));
    expect(await screen.findByText(/آمادهٔ تحویل است/)).toBeInTheDocument();
  });

  it("رد: علت الزامی و تعداد معیوب از صف بیشتر نباشد", async () => {
    const calls = mockApi({
      "GET /runs/7": () => ({ status: 200, body: atQc() }),
      "POST /runs/7/qc": () => ({ status: 200, body: atQc({ pending_decision: true, actions: [], outstanding_defects: 3 }) }),
    });
    renderRun();
    await userEvent.click(await screen.findByRole("button", { name: "رد" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت رد" }));
    expect(await within(dlg).findByText(/علت رد را بنویسید/)).toBeInTheDocument();
    expect(within(dlg).getByText("حداقل یک قطعهٔ معیوب لازم است.")).toBeInTheDocument();
    const count = within(dlg).getByLabelText(/تعداد قطعهٔ معیوب/);
    await userEvent.clear(count);
    await userEvent.type(count, "20");
    await userEvent.type(within(dlg).getByLabelText(/علت رد/), "درز کج");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت رد" }));
    expect(await within(dlg).findByText(/از قطعات در صف کنترل \(۱۴\) بیشتر است/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.clear(count);
    await userEvent.type(count, "3");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت رد" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ result: "fail", reason: "درز کج", defective_qty: 3 }));
    expect((await screen.findAllByText(/منتظر تصمیم مدیر/)).length).toBeGreaterThan(0);
  });

  it("تصمیم دوباره‌کاری مرحلهٔ بازگشت می‌خواهد و فقط برای دارندهٔ مجوز دیده می‌شود", async () => {
    const pending = atQc({ pending_decision: true, outstanding_defects: 3, actions: ["decide"], checks: [{ id: 1, result: "fail", reason: "درز کج", decision: null, decided_by_name: null, created_at: "2026-12-04T10:00:00Z" }] });
    const calls = mockApi({
      "GET /runs/7": () => ({ status: 200, body: pending }),
      "POST /runs/7/decision": () => ({ status: 200, body: run({ status: "rework", order_status: "rework", actions: ["log"] }) }),
    });
    renderRun();
    expect(await screen.findByText(/رد: درز کج|رد: درز کج — بدون تصمیم/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "تصمیم دربارهٔ قطعات معیوب" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت تصمیم" }));
    expect(await within(dlg).findByText("تصمیم را انتخاب کنید.")).toBeInTheDocument();
    await userEvent.selectOptions(within(dlg).getByLabelText(/^تصمیم/), "rework");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت تصمیم" }));
    expect(await within(dlg).findByText("مرحلهٔ بازگشت را انتخاب کنید.")).toBeInTheDocument();
    await userEvent.selectOptions(within(dlg).getByLabelText(/بازگشت به مرحلهٔ/), "sewing");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت تصمیم" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ decision: "rework", step_code: "sewing" }));
  });

  it("بازرس در انتظار تصمیم دکمهٔ تصمیم ندارد", async () => {
    mockApi({ "GET /runs/7": () => ({ status: 200, body: atQc({ pending_decision: true, outstanding_defects: 3, actions: [] }) }) });
    renderRun();
    await screen.findByText(/منتظر تصمیم مدیر/);
    expect(screen.queryByRole("button", { name: "تصمیم دربارهٔ قطعات معیوب" })).toBeNull();
    expect(screen.queryByRole("button", { name: "قبول" })).toBeNull();
  });
});

describe("فهرست تولید و شروع", () => {
  it("سفارش‌های مواد تخصیص‌یافته را نشان می‌دهد و شروع تولید می‌فرستد", async () => {
    const calls = mockApi({
      "GET /orders": () => ({ status: 200, body: { items: [{ id: 12, customer_id: 1, customer_name: "علی رضایی", status: "materials_allocated", due_date: "2026-12-20", total_price: 100, items_count: 2, created_at: "2026-12-01T08:00:00Z" }], total: 1, limit: 10, offset: 0 } }),
      "GET /runs": () => ({ status: 200, body: { items: [], total: 0, limit: 10, offset: 0 } }),
      "POST /runs": () => ({ status: 201, body: run() }),
      "GET /runs/7": () => ({ status: 200, body: run() }),
    });
    render(<MemoryRouter initialEntries={["/production"]}><Routes><Route path="/production" element={<ProductionPage />} /><Route path="/production/:id" element={<RunPage />} /></Routes></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "شروع تولید" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ order_id: 12 }));
    expect(await screen.findByText("تولید سفارش ۱۲")).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/orders")?.query.get("status")).toBe("materials_allocated");
  });

  it("کاربر بدون مجوز ثبت، بخش شروع تولید را نمی‌بیند", async () => {
    perms = ["production:read"];
    mockApi({ "GET /runs": () => ({ status: 200, body: { items: [], total: 0, limit: 10, offset: 0 } }) });
    render(<MemoryRouter><ProductionPage /></MemoryRouter>);
    await screen.findByText("هنوز تولیدی شروع نشده است.");
    expect(screen.queryByText(/آمادهٔ شروع تولید/)).toBeNull();
  });

  it("در صفحهٔ سفارش، دکمهٔ شروع تولید فقط با action مجاز سرور نمایش داده می‌شود", async () => {
    const order: OrderDetail = {
      id: 12, customer_id: 1, customer_name: "علی", status: "materials_allocated", due_date: "2026-12-20", total_price: 100,
      price_approved_by: 1, price_approved_at: "2026-12-01T09:00:00Z", note: null, created_at: "2026-12-01T08:00:00Z", created_by: 2,
      items: [], actions: ["start_production", "cancel"], next_statuses: ["in_production", "cancelled"],
    };
    let current = order;
    mockApi({
      "GET /orders/12": () => ({ status: 200, body: current }),
      "GET /runs": () => ({ status: 200, body: { items: [], total: 0, limit: 5, offset: 0 } }),
    });
    const view = render(<MemoryRouter initialEntries={["/orders/12"]}><Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes></MemoryRouter>);
    expect(await screen.findByRole("button", { name: "شروع تولید" })).toBeInTheDocument();
    view.unmount();
    current = { ...order, actions: ["cancel"] };
    render(<MemoryRouter initialEntries={["/orders/12"]}><Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes></MemoryRouter>);
    await screen.findByText(/سفارش شمارهٔ ۱۲/);
    expect(screen.queryByRole("button", { name: "شروع تولید" })).toBeNull();
  });
});

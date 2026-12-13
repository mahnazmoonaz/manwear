import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { CostParams, CostReport, CostRow } from "../api/types";
import { FinancePage } from "./FinancePage";

let perms: string[] = ["finance:entry", "report:finance", "costing:edit"];
vi.mock("../auth/AuthContext", () => ({ useCan: (code: string) => perms.includes(code), useAuth: () => ({ user: null }) }));

interface Call { url: string; method: string; body: any }
function mockApi(routes: Record<string, (call: Call) => { status: number; body: unknown }>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const path = String(input).replace("/api/v1", "").split("?")[0];
      const call: Call = { url: path, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined };
      calls.push(call);
      const h = routes[`${call.method} ${path}`] ?? (path === "/finance/entries" ? () => ({ status: 200, body: { items: [], total: 0, limit: 10, offset: 0 } }) : undefined);
      const r = h ? h(call) : { status: 404, body: { code: "not_found", message: "پیدا نشد" } };
      return Promise.resolve(new Response(JSON.stringify(r.body), { status: r.status, headers: { "Content-Type": "application/json" } }));
    }),
  );
  return calls;
}
beforeEach(() => { perms = ["finance:entry", "report:finance", "costing:edit"]; });
afterEach(() => vi.unstubAllGlobals());

const params: CostParams = {
  labor_rates: [
    { step_code: "cutting", step_name: "برش", amount: 5_000 }, { step_code: "sewing", step_name: "دوخت", amount: null },
    { step_code: "ironing", step_name: "اتو", amount: null }, { step_code: "qc", step_name: "کنترل کیفیت", amount: null },
    { step_code: "packaging", step_name: "بسته‌بندی", amount: null },
  ],
  overhead: { percent: 10, base: "labor" },
};
const report = (over: Partial<CostReport> = {}): CostReport => ({
  order_id: 12, frozen: true, frozen_at: "2026-12-05T08:00:00Z", provisional: false,
  materials: [{ material_id: 1, name: "پارچه", unit: "متر", qty: 13, avg_cost: 106_154, amount: 1_380_000 }],
  labor: [{ step_code: "cutting", name: "برش", rate: 5_000, qty: 14, amount: 70_000 }, { step_code: "sewing", name: "دوخت", rate: null, qty: 12, amount: 0 }],
  overhead: { percent: 10, base: "labor", amount: 7_000 },
  materials_cost: 1_380_000, labor_cost: 70_000, overhead_cost: 7_000, total_cost: 1_457_000, qty: 12, unit_cost: 121_417,
  warnings: [{ code: "missing_labor_rate", message: "نرخ دستمزد مرحلهٔ «دوخت» تعریف نشده؛ دستمزد آن صفر حساب شد." }], ...over,
});
const row: CostRow = { order_id: 12, customer_name: "علی رضایی", delivered_at: "2026-12-05T08:00:00Z", delivered_qty: 12, materials_cost: 1, labor_cost: 1, overhead_cost: 1, total_cost: 1_457_000, unit_cost: 121_417, has_warnings: true };
const list = { items: [row], total: 1, limit: 10, offset: 0 };

async function openCostTab() {
  render(<MemoryRouter><FinancePage /></MemoryRouter>);
  await userEvent.click(screen.getByRole("tab", { name: "بهای تمام‌شده" }));
}

describe("پارامترهای بهای تمام‌شده", () => {
  it("مدیر نرخ‌ها را می‌بیند و فقط مقدارهای واردشده را با PUT می‌فرستد", async () => {
    const calls = mockApi({
      "GET /costing/params": () => ({ status: 200, body: params }),
      "GET /costing/orders": () => ({ status: 200, body: list }),
      "PUT /costing/params": () => ({ status: 200, body: { ...params, labor_rates: params.labor_rates.map((r) => (r.step_code === "sewing" ? { ...r, amount: 20_000 } : r)) } }),
    });
    await openCostTab();
    const cutting = await screen.findByLabelText(/نرخ برش/);
    expect(cutting).toHaveValue("5000");
    const sewing = screen.getByLabelText(/نرخ دوخت/);
    await userEvent.type(sewing, "۲۰۰۰۰");
    await userEvent.click(screen.getByRole("button", { name: "ذخیرهٔ پارامترها" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
      labor_rates: [{ step_code: "cutting", amount: 5000 }, { step_code: "sewing", amount: 20000 }], overhead: { percent: 10, base: "labor" },
    }));
    expect(await screen.findByText(/سفارش‌های تحویل‌شده با نرخ‌های قبلی ثابت می‌مانند/)).toBeInTheDocument();
  });

  it("مقدار نامعتبر قبل از ارسال رد می‌شود", async () => {
    const calls = mockApi({ "GET /costing/params": () => ({ status: 200, body: params }), "GET /costing/orders": () => ({ status: 200, body: list }) });
    await openCostTab();
    await userEvent.type(await screen.findByLabelText(/نرخ دوخت/), "12.5");
    const pct = screen.getByLabelText("درصد سربار");
    await userEvent.clear(pct);
    await userEvent.type(pct, "900");
    await userEvent.click(screen.getByRole("button", { name: "ذخیرهٔ پارامترها" }));
    expect(await screen.findByText("عدد صحیح (ریال) وارد کنید.")).toBeInTheDocument();
    expect(screen.getByText(/عددی بین ۰ و ۵۰۰/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("حسابدار فقط می‌بیند و فرم ویرایش ندارد", async () => {
    perms = ["finance:entry", "report:finance"];
    mockApi({ "GET /costing/params": () => ({ status: 200, body: params }), "GET /costing/orders": () => ({ status: 200, body: list }) });
    await openCostTab();
    expect((await screen.findAllByText("تعریف نشده", { selector: "b" })).length).toBe(4);      // چهار مرحله بدون نرخ
    expect(screen.queryByRole("button", { name: "ذخیرهٔ پارامترها" })).toBeNull();
    expect(screen.queryByLabelText(/نرخ برش/)).toBeNull();
    expect(screen.getByText("۱۰٪ از دستمزد")).toBeInTheDocument();
  });
});

describe("گزارش بهای هر سفارش", () => {
  it("فهرست سفارش‌های تحویل‌شده و گزارش با هشدار نرخ ناقص و بهای هر واحد", async () => {
    mockApi({
      "GET /costing/params": () => ({ status: 200, body: params }),
      "GET /costing/orders": () => ({ status: 200, body: list }),
      "GET /orders/12/cost": () => ({ status: 200, body: report() }),
    });
    await openCostTab();
    expect(await screen.findByText("نرخ ناقص")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "گزارش" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText(/ثابت‌شده در لحظهٔ تحویل/)).toBeInTheDocument();
    expect(within(dlg).getByRole("alert")).toHaveTextContent("نرخ دستمزد مرحلهٔ «دوخت» تعریف نشده");
    expect(within(dlg).getByText("۱٬۴۵۷٬۰۰۰ ریال")).toBeInTheDocument();           // بهای تمام‌شدهٔ سفارش
    expect(within(dlg).getByText("۱۲۱٬۴۱۷ ریال")).toBeInTheDocument();             // بهای هر واحد
    expect(within(dlg).getByText(/۱۰٪ از دستمزد/)).toBeInTheDocument();
    expect(within(dlg).getByText("تعداد سالمِ تحویل‌شده")).toBeInTheDocument();
  });

  it("گزارش موقتِ سفارش تحویل‌نشده از روی شمارهٔ سفارش؛ بدون دکمهٔ محاسبهٔ مجدد", async () => {
    mockApi({
      "GET /costing/params": () => ({ status: 200, body: params }),
      "GET /costing/orders": () => ({ status: 200, body: { items: [], total: 0, limit: 10, offset: 0 } }),
      "GET /orders/30/cost": () => ({ status: 200, body: report({ order_id: 30, frozen: false, frozen_at: null, provisional: true, warnings: [] }) }),
    });
    await openCostTab();
    await userEvent.type(await screen.findByLabelText(/شمارهٔ سفارش/), "۳۰");
    await userEvent.click(screen.getByRole("button", { name: "نمایش گزارش" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText(/محاسبهٔ موقت/)).toBeInTheDocument();
    expect(within(dlg).getByText("تعداد سالمِ تولیدشده")).toBeInTheDocument();
    expect(within(dlg).queryByRole("button", { name: /محاسبهٔ مجدد/ })).toBeNull();
  });

  it("محاسبهٔ مجدد فقط برای مدیر و بعد از تأیید", async () => {
    const calls = mockApi({
      "GET /costing/params": () => ({ status: 200, body: params }),
      "GET /costing/orders": () => ({ status: 200, body: list }),
      "GET /orders/12/cost": () => ({ status: 200, body: report() }),
      "POST /orders/12/cost/refresh": () => ({ status: 200, body: report({ total_cost: 2_000_000, unit_cost: 166_667, warnings: [] }) }),
    });
    await openCostTab();
    await userEvent.click(await screen.findByRole("button", { name: "گزارش" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(await within(dlg).findByRole("button", { name: "محاسبهٔ مجدد با نرخ‌های فعلی" }));
    expect(calls.some((c) => c.method === "POST")).toBe(false);                      // هنوز تأیید نشده
    const confirm = (await screen.findAllByRole("dialog")).at(-1)!;
    await userEvent.click(within(confirm).getByRole("button", { name: "محاسبهٔ مجدد" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/orders/12/cost/refresh" && c.method === "POST")).toBe(true));
    expect(await screen.findByText("۲٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument();
  });

  it("حسابدار دکمهٔ محاسبهٔ مجدد را نمی‌بیند", async () => {
    perms = ["finance:entry", "report:finance"];
    mockApi({
      "GET /costing/params": () => ({ status: 200, body: params }), "GET /costing/orders": () => ({ status: 200, body: list }),
      "GET /orders/12/cost": () => ({ status: 200, body: report() }),
    });
    await openCostTab();
    await userEvent.click(await screen.findByRole("button", { name: "گزارش" }));
    const dlg = await screen.findByRole("dialog");
    await within(dlg).findByText(/ثابت‌شده در لحظهٔ تحویل/);
    expect(within(dlg).queryByRole("button", { name: /محاسبهٔ مجدد/ })).toBeNull();
  });
});

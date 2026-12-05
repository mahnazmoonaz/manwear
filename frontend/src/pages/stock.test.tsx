import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { Needs, OrderDetail, StockRow } from "../api/types";
import { InventoryPage } from "./InventoryPage";
import { OrderDetailPage } from "./OrderDetailPage";

let perms: string[] = ["stock:read", "stock:receipt", "sensitive.stock_adjust"];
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
beforeEach(() => { perms = ["stock:read", "stock:receipt", "sensitive.stock_adjust"]; });
afterEach(() => vi.unstubAllGlobals());

const fabric: StockRow = { material_id: 1, name: "پارچه", unit: "متر", min_stock: 10, is_active: true, stock: 5, reserved: 2, available: 3, below_min: true };
const button: StockRow = { material_id: 2, name: "دکمه", unit: "عدد", min_stock: 0, is_active: true, stock: 100, reserved: 0, available: 100, below_min: false };
const stockPage = (items: StockRow[]) => ({ items, total: items.length, limit: 10, offset: 0 });
const baseRoutes = {
  "GET /stock": () => ({ status: 200, body: stockPage([fabric, button]) }),
  "GET /stock/alerts": () => ({ status: 200, body: stockPage([fabric]) }),
};

describe("صفحهٔ انبار", () => {
  it("موجودی، رزرو، قابل‌استفاده و هشدار حداقل را نشان می‌دهد", async () => {
    mockApi(baseRoutes);
    render(<MemoryRouter><InventoryPage /></MemoryRouter>);
    expect(await screen.findByText("زیر حداقل")).toBeInTheDocument();
    expect(await screen.findByText("هشدار: موجودی ۱ ماده کمتر از حداقل است.")).toBeInTheDocument();
    const row = screen.getByText("پارچه").closest("tr")!;
    expect(within(row).getByText("۵")).toBeInTheDocument();   // موجودی
    expect(within(row).getByText("۳")).toBeInTheDocument();   // قابل‌استفاده
  });

  it("رسید: مقدار و قیمت الزامی است و با مقدار درست POST می‌شود", async () => {
    const calls = mockApi({ ...baseRoutes, "POST /stock/receipt": () => ({ status: 201, body: { id: 1 } }) });
    render(<MemoryRouter><InventoryPage /></MemoryRouter>);
    const row = (await screen.findByText("پارچه")).closest("tr")!;
    await userEvent.click(within(row).getByRole("button", { name: "رسید" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت رسید" }));
    expect(await within(dlg).findByText(/مقدار مثبت وارد کنید/)).toBeInTheDocument();
    expect(within(dlg).getByText("قیمت واحد (ریال) را وارد کنید.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.type(within(dlg).getByLabelText(/^مقدار/), "۱۲٫۵");
    await userEvent.type(within(dlg).getByLabelText(/قیمت واحد/), "۱۲۰۰۰۰");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت رسید" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ material_id: 1, qty: 12.5, unit_cost: 120000 }));
  });

  it("اصلاح موجودی: اول پیش‌نمایش اثر، بعد ثبت؛ کاهش بیشتر از موجودی رد می‌شود", async () => {
    const calls = mockApi({ ...baseRoutes, "POST /stock/adjust": () => ({ status: 201, body: { id: 1 } }) });
    render(<MemoryRouter><InventoryPage /></MemoryRouter>);
    const row = (await screen.findByText("پارچه")).closest("tr")!;
    await userEvent.click(within(row).getByRole("button", { name: "اصلاح موجودی" }));
    const dlg = await screen.findByRole("dialog");
    const qty = within(dlg).getByLabelText(/مقدار اصلاح/);
    await userEvent.type(qty, "-6");
    await userEvent.type(within(dlg).getByLabelText(/علت اصلاح/), "شمارش مجدد");
    await userEvent.click(within(dlg).getByRole("button", { name: "ادامه" }));
    expect(await within(dlg).findByText("موجودی نمی‌تواند منفی شود.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.clear(qty);
    await userEvent.type(qty, "-2.5");
    await userEvent.click(within(dlg).getByRole("button", { name: "ادامه" }));
    const confirm = await screen.findByText(/از ۵ به ۲٫۵ متر تغییر می‌کند/);
    expect(confirm).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);   // هنوز ثبت نشده
    await userEvent.click(screen.getByRole("button", { name: "ثبت اصلاح" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ material_id: 1, qty: -2.5, reason: "شمارش مجدد" }));
  });

  it("دکمه‌های رسید و اصلاح بدون مجوز نمایش داده نمی‌شوند", async () => {
    perms = ["stock:read"];
    mockApi(baseRoutes);
    render(<MemoryRouter><InventoryPage /></MemoryRouter>);
    const row = (await screen.findByText("پارچه")).closest("tr")!;
    expect(within(row).getByRole("button", { name: "حرکات" })).toBeInTheDocument();
    expect(within(row).queryByRole("button", { name: "رسید" })).toBeNull();
    expect(within(row).queryByRole("button", { name: "اصلاح موجودی" })).toBeNull();
  });

  it("حرکات ماده را با موجودی پس از هر حرکت نشان می‌دهد", async () => {
    mockApi({
      ...baseRoutes,
      "GET /materials/1/moves": () => ({
        status: 200,
        body: { items: [{ id: 2, material_id: 1, type: "issue", qty: -4, balance_after: 6, ref_type: "order", ref_id: 12, unit_cost: null, created_at: "2026-12-02T08:00:00Z", created_by_name: "ali" },
                        { id: 1, material_id: 1, type: "receipt", qty: 10, balance_after: 10, ref_type: null, ref_id: null, unit_cost: 100000, created_at: "2026-12-01T08:00:00Z", created_by_name: "boss" }], total: 2, limit: 8, offset: 0 },
      }),
    });
    render(<MemoryRouter><InventoryPage /></MemoryRouter>);
    const row = (await screen.findByText("پارچه")).closest("tr")!;
    await userEvent.click(within(row).getByRole("button", { name: "حرکات" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText("حواله")).toBeInTheDocument();
    expect(within(dlg).getByRole("link", { name: "سفارش ۱۲" })).toHaveAttribute("href", "/orders/12");
    expect(within(dlg).getByText("رسید")).toBeInTheDocument();
  });
});

describe("نیاز مواد در صفحهٔ سفارش", () => {
  const order: OrderDetail = {
    id: 12, customer_id: 1, customer_name: "علی رضایی", status: "approved", due_date: "2026-12-20", total_price: 1000,
    price_approved_by: 1, price_approved_at: "2026-12-01T09:00:00Z", note: null, created_at: "2026-12-01T08:00:00Z", created_by: 2,
    items: [], actions: ["check_materials", "cancel"], next_statuses: ["materials_check", "cancelled"],
  };
  const needs = (over: Partial<Needs> = {}): Needs => ({
    order_id: 12, status: "approved", sufficient: false, has_reservation: false,
    lines: [{ material_id: 1, material_name: "پارچه", unit: "متر", required: 22.05, issued: 0, remaining: 22.05, stock: 10, reserved_by_others: 2, available: 8, shortfall: 14.05 }],
    ...over,
  });
  const renderDetail = () =>
    render(<MemoryRouter initialEntries={["/orders/12"]}><Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes></MemoryRouter>);

  it("کسری را نشان می‌دهد و بعد از «محاسبه نیاز مواد» وضعیت را تازه می‌کند", async () => {
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: order }),
      "GET /orders/12/material-needs": () => ({ status: 200, body: needs() }),
      "POST /orders/12/material-needs": () => ({ status: 200, body: needs({ status: "waiting_purchase" }) }),
    });
    renderDetail();
    expect(await screen.findByText(/کسری دارد: پارچه \(۱۴٫۰۵ متر\)/)).toBeInTheDocument();
    expect(screen.getByText("۲۲٫۰۵")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "حواله مواد" })).toBeNull();   // اجازهٔ حواله ندارد
    await userEvent.click(screen.getByRole("button", { name: "محاسبه نیاز مواد" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/orders/12/material-needs")).toBe(true));
  });

  it("حواله فقط وقتی موجودی کافی است فعال می‌شود و با تأیید POST می‌شود", async () => {
    const ok = needs({ status: "materials_check", sufficient: true, has_reservation: true, lines: [{ ...needs().lines[0], shortfall: 0, available: 30 }] });
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: { ...order, status: "materials_check", actions: ["allocate", "cancel"] } }),
      "GET /orders/12/material-needs": () => ({ status: 200, body: ok }),
      "POST /orders/12/allocate": () => ({ status: 200, body: needs({ status: "materials_allocated", sufficient: true }) }),
    });
    renderDetail();
    expect(await screen.findByText(/موجودی کافی است \(مواد رزرو شده\)/)).toBeInTheDocument();
    const allocate = screen.getByRole("button", { name: "حواله مواد" });
    expect(allocate).toBeEnabled();
    await userEvent.click(allocate);
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "ثبت حواله" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/orders/12/allocate")).toBe(true));
  });

  it("با کسری دکمهٔ حواله غیرفعال است", async () => {
    mockApi({
      "GET /orders/12": () => ({ status: 200, body: { ...order, status: "waiting_purchase", actions: ["allocate", "cancel"] } }),
      "GET /orders/12/material-needs": () => ({ status: 200, body: needs({ status: "waiting_purchase" }) }),
    });
    renderDetail();
    expect(await screen.findByRole("button", { name: "حواله مواد" })).toBeDisabled();
  });

  it("بدون مجوز مشاهده موجودی بخش نیاز مواد نمایش داده نمی‌شود", async () => {
    perms = [];
    mockApi({ "GET /orders/12": () => ({ status: 200, body: order }) });
    renderDetail();
    await screen.findByText(/سفارش شمارهٔ ۱۲/);
    expect(screen.queryByText("نیاز مواد")).toBeNull();
  });
});

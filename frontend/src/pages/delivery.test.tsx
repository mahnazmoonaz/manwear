import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { DashboardData, OrderDetail } from "../api/types";
import { DashboardPage } from "./DashboardPage";
import { OrderDetailPage } from "./OrderDetailPage";

vi.mock("../auth/AuthContext", () => ({ useCan: () => false, useAuth: () => ({ user: null }) }));

interface Call { url: string; method: string; body: any }
function mockApi(routes: Record<string, (call: Call) => { status: number; body: unknown }>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const path = String(input).replace("/api/v1", "").split("?")[0];
      const call: Call = { url: path, method: init?.method ?? "GET", body: init?.body ? JSON.parse(String(init.body)) : undefined };
      calls.push(call);
      const h = routes[`${call.method} ${path}`];
      const r = h ? h(call) : { status: 404, body: { code: "not_found", message: "پیدا نشد" } };
      return Promise.resolve(new Response(JSON.stringify(r.body), { status: r.status, headers: { "Content-Type": "application/json" } }));
    }),
  );
  return calls;
}
afterEach(() => vi.unstubAllGlobals());

const base: OrderDetail = {
  id: 12, customer_id: 1, customer_name: "علی رضایی", status: "ready", due_date: "2026-12-20", total_price: 14_000_000,
  price_approved_by: 1, price_approved_at: "2026-12-01T09:00:00Z", note: null, created_at: "2026-12-01T08:00:00Z", created_by: 2,
  items: [], actions: ["deliver"], next_statuses: ["delivered"], delivered_at: null,
  to_deliver: [
    { variant_id: 1, product_name: "کت", sku: "C-L-B", size: "L", color: "مشکی", qty: 10, ordered_qty: 10, unit_price: 1_000_000, amount: 10_000_000 },
    { variant_id: 2, product_name: "کت", sku: "C-M-B", size: "M", color: "مشکی", qty: 3, ordered_qty: 4, unit_price: 1_000_000, amount: 3_000_000 },
  ],
  delivered_amount: null, received_amount: null, balance: null,
};
const delivered = (over: Partial<OrderDetail> = {}): OrderDetail => ({
  ...base, status: "delivered", actions: ["record_payment"], to_deliver: [], delivered_at: "2026-12-05T08:00:00Z",
  delivered_amount: 13_000_000, received_amount: 5_000_000, balance: 8_000_000, ...over,
});
const renderDetail = () =>
  render(<MemoryRouter initialEntries={["/orders/12"]}><Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes></MemoryRouter>);

describe("تحویل سفارش", () => {
  it("جدول محصول آماده، تعداد کمتر از سفارش و پیش‌نمایش تحویل", async () => {
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: base }),
      "POST /orders/12/deliver": () => ({ status: 200, body: delivered() }),
    });
    renderDetail();
    expect(await screen.findByText("۳ از ۴")).toBeInTheDocument();
    expect(screen.getByText(/مبلغ تحویل بر اساس تعداد واقعی محاسبه می‌شود/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "تحویل سفارش" }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/۱۳ قطعه از انبار محصول خارج می‌شود و مبلغ تحویل ۱۳٬۰۰۰٬۰۰۰ ریال است/)).toBeInTheDocument();

    // دریافتی بیشتر از مبلغ تحویل رد می‌شود
    const amount = within(dlg).getByLabelText(/مبلغ دریافتیِ همین لحظه/);
    await userEvent.type(amount, "۱۴۰۰۰۰۰۰");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت تحویل" }));
    expect(await within(dlg).findByText(/بیشتر است/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.clear(amount);
    await userEvent.type(amount, "۵۰۰۰۰۰۰");
    await userEvent.type(within(dlg).getByLabelText(/یادداشت دریافت/), "چک اول");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت تحویل" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ received_amount: 5_000_000, note: "چک اول" }));
    // پس از تحویل: مبلغ‌ها و مانده حساب
    expect(await screen.findByText("۸٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تحویل سفارش" })).toBeNull();
  });

  it("تحویل نسیه: مبلغ خالی به‌صورت صفر ارسال می‌شود", async () => {
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: base }),
      "POST /orders/12/deliver": () => ({ status: 200, body: delivered({ received_amount: 0, balance: 13_000_000 }) }),
    });
    renderDetail();
    await userEvent.click(await screen.findByRole("button", { name: "تحویل سفارش" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "ثبت تحویل" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ received_amount: 0 }));
  });

  it("بدون مجوز تحویل فقط جدول دیده می‌شود", async () => {
    mockApi({ "GET /orders/12": () => ({ status: 200, body: { ...base, actions: [] } }) });
    renderDetail();
    expect(await screen.findByText("۳ از ۴")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تحویل سفارش" })).toBeNull();
  });

  it("خطای سرور هنگام تحویل به فارسی نمایش داده می‌شود", async () => {
    mockApi({
      "GET /orders/12": () => ({ status: 200, body: base }),
      "POST /orders/12/deliver": () => ({ status: 409, body: { code: "nothing_to_deliver", message: "محصول آماده‌ای برای تحویل این سفارش در انبار نیست." } }),
    });
    renderDetail();
    await userEvent.click(await screen.findByRole("button", { name: "تحویل سفارش" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت تحویل" }));
    expect(await within(dlg).findByText(/محصول آماده‌ای برای تحویل این سفارش در انبار نیست/)).toBeInTheDocument();
  });
});

describe("دریافت وجه و بستن سفارش", () => {
  it("دریافت بیش از مانده رد می‌شود؛ بعد از تسویه فقط «بستن» می‌ماند", async () => {
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: delivered() }),
      "POST /orders/12/payments": () => ({ status: 201, body: delivered({ received_amount: 13_000_000, balance: 0, actions: ["close"] }) }),
      "POST /orders/12/close": () => ({ status: 200, body: delivered({ status: "closed", received_amount: 13_000_000, balance: 0, actions: [] }) }),
    });
    renderDetail();
    expect(await screen.findByText("۸٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "بستن سفارش" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "ثبت دریافت وجه" }));
    const dlg = await screen.findByRole("dialog");
    const amount = within(dlg).getByLabelText(/مبلغ دریافتی/);
    await userEvent.type(amount, "۹۰۰۰۰۰۰");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت دریافت" }));
    expect(await within(dlg).findByText(/از مانده حساب/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.clear(amount);
    await userEvent.type(amount, "۸۰۰۰۰۰۰");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت دریافت" }));
    await waitFor(() => expect(calls.find((c) => c.url === "/orders/12/payments")?.body).toEqual({ amount: 8_000_000 }));

    await userEvent.click(await screen.findByRole("button", { name: "بستن سفارش" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "بستن" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/orders/12/close")).toBe(true));
    expect(await screen.findByText("بسته‌شده", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "ثبت دریافت وجه" })).toBeNull();
  });
});

describe("داشبورد", () => {
  const data = (over: Partial<DashboardData> = {}): DashboardData => ({
    month: { from: "2026-11-22", to: "2026-12-21", label: "آذر 1405" },
    cards: { open_orders: 7, in_production: 2, low_stock: 3, month_sales: 25_000_000, month_orders: 4 },
    alerts: [
      { code: "overdue_orders", level: "danger", title: "سفارش‌های دارای تأخیر در تحویل", count: 7, items: [{ label: "سفارش 5 — علی (موعد 1405/09/01)", path: "/orders/5" }] },
      { code: "low_stock", level: "warning", title: "موجودی مواد کمتر از حداقل است", count: 1, items: [{ label: "پارچه: موجودی 5 از حداقل 10 متر", path: "/inventory" }] },
    ],
    ...over,
  });

  it("کارت‌ها، فروش ماه شمسی و هشدارهای لینک‌دار", async () => {
    mockApi({ "GET /dashboard": () => ({ status: 200, body: data() }) });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);
    expect(await screen.findByText("سفارش‌های باز")).toBeInTheDocument();
    expect(screen.getByText("۷", { selector: "a" })).toHaveAttribute("href", "/orders");
    expect(screen.getByText("فروش آذر ۱۴۰۵")).toBeInTheDocument();
    expect(screen.getByText("۲۵٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument();
    expect(screen.getByText("موجودی کم")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /سفارش 5 — علی/ })).toHaveAttribute("href", "/orders/5");
    expect(screen.getByText("و ۶ مورد دیگر")).toBeInTheDocument();         // ۷ تأخیر، ۱ نمایش‌داده‌شده
  });

  it("کارت‌های بدون مجوز (موجودی/فروش) نمایش داده نمی‌شود؛ بدون هشدار پیام می‌دهد", async () => {
    mockApi({ "GET /dashboard": () => ({ status: 200, body: data({ cards: { open_orders: 1, in_production: 0, low_stock: null, month_sales: null, month_orders: null }, alerts: [] }) }) });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);
    expect(await screen.findByText("هشداری وجود ندارد.")).toBeInTheDocument();
    expect(screen.queryByText("موجودی کم")).toBeNull();
    expect(screen.queryByText(/^فروش/)).toBeNull();
  });

  it("خطای سرور", async () => {
    mockApi({ "GET /dashboard": () => ({ status: 403, body: { code: "forbidden", message: "شما اجازهٔ انجام این کار را ندارید." } }) });
    render(<MemoryRouter><DashboardPage /></MemoryRouter>);
    expect(await screen.findByText("شما اجازهٔ انجام این کار را ندارید.")).toBeInTheDocument();
  });
});

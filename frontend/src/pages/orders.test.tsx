import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { OrderDetail } from "../api/types";
import { OrderDetailPage } from "./OrderDetailPage";
import { OrderFormPage } from "./OrderFormPage";
import { OrdersPage } from "./OrdersPage";

vi.mock("../auth/AuthContext", () => ({ useCan: () => true, useAuth: () => ({ user: null }) }));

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
afterEach(() => vi.unstubAllGlobals());

const baseOrder: OrderDetail = {
  id: 12, customer_id: 1, customer_name: "علی رضایی", status: "pending_approval", due_date: "2026-12-20",
  total_price: 20_000_000, price_approved_by: null, price_approved_at: null, note: null,
  created_at: "2026-12-01T08:00:00Z", created_by: 2,
  items: [{ id: 5, variant_id: 3, product_id: 1, product_name: "کت", sku: "C-L-B", size: "L", color: "مشکی", qty: 10, unit_price: 2_000_000, line_total: 20_000_000 }],
  actions: ["approve", "cancel"], next_statuses: ["approved", "cancelled"],
};

const renderDetail = () =>
  render(
    <MemoryRouter initialEntries={["/orders/12"]}>
      <Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes>
    </MemoryRouter>,
  );

describe("صفحهٔ جزئیات سفارش", () => {
  it("فقط دکمه‌های مجاز سرور را نشان می‌دهد", async () => {
    mockApi({ "GET /orders/12": () => ({ status: 200, body: baseOrder }) });
    renderDetail();
    expect(await screen.findByRole("button", { name: "تأیید سفارش" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "لغو سفارش" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "ارسال برای تأیید" })).toBeNull();
    expect(screen.queryByRole("link", { name: "ویرایش" })).toBeNull();
    // نوار وضعیت: مرحلهٔ فعلی مشخص است
    expect(screen.getByText("در انتظار تأیید", { selector: "li" })).toHaveAttribute("aria-current", "step");
  });

  it("پیش‌نویس با مجوز فروش: ویرایش و ارسال", async () => {
    mockApi({ "GET /orders/12": () => ({ status: 200, body: { ...baseOrder, status: "draft", actions: ["edit", "submit"] } }) });
    renderDetail();
    expect(await screen.findByRole("link", { name: "ویرایش" })).toHaveAttribute("href", "/orders/12/edit");
    expect(screen.getByRole("button", { name: "ارسال برای تأیید" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تأیید سفارش" })).toBeNull();
  });

  it("بدون عملیات مجاز هیچ دکمه‌ای نیست و سفارش لغوشده بنر دارد", async () => {
    mockApi({ "GET /orders/12": () => ({ status: 200, body: { ...baseOrder, status: "cancelled", actions: [] } }) });
    renderDetail();
    expect(await screen.findByText(/این سفارش لغو شده است/)).toBeInTheDocument();
    for (const name of ["تأیید سفارش", "لغو سفارش", "ارسال برای تأیید"]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("list", { name: "وضعیت سفارش" })).toBeNull();
  });

  it("تأیید: پیش‌نمایش مبلغ و ارسال قیمت/موعد اصلاح‌شده", async () => {
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: baseOrder }),
      "POST /orders/12/approve": () => ({ status: 200, body: { ...baseOrder, status: "approved", actions: ["cancel"], total_price: 18_000_000, price_approved_at: "2026-12-01T09:00:00Z" } }),
    });
    renderDetail();
    await userEvent.click(await screen.findByRole("button", { name: "تأیید سفارش" }));
    const dlg = await screen.findByRole("dialog");
    const price = within(dlg).getByLabelText(/قیمت واحد: کت/);
    await userEvent.clear(price);
    await userEvent.type(price, "۱۸۰۰۰۰۰");
    expect(within(dlg).getByText("۱۸٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument(); // ۱۰ × ۱٬۸۰۰٬۰۰۰
    await userEvent.click(within(dlg).getByRole("button", { name: "تأیید نهایی" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/orders/12/approve")).toBe(true));
    expect(calls.find((c) => c.url === "/orders/12/approve")!.body).toEqual({ due_date: "2026-12-20", items: [{ item_id: 5, unit_price: 1_800_000 }] });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByRole("button", { name: "تأیید سفارش" })).toBeNull();
    expect(screen.getByText("تأییدشده", { selector: ".badge" })).toBeInTheDocument();
  });

  it("لغو بدون علت ارسال نمی‌شود و با علت POST می‌شود", async () => {
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: baseOrder }),
      "POST /orders/12/cancel": () => ({ status: 200, body: { ...baseOrder, status: "cancelled", actions: [] } }),
    });
    renderDetail();
    await userEvent.click(await screen.findByRole("button", { name: "لغو سفارش" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "لغو سفارش" }));
    expect(await within(dlg).findByText(/علت لغو را بنویسید/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(within(dlg).getByLabelText(/علت لغو/), "انصراف مشتری");
    await userEvent.click(within(dlg).getByRole("button", { name: "لغو سفارش" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ reason: "انصراف مشتری" }));
    expect(await screen.findByText(/این سفارش لغو شده است/)).toBeInTheDocument();
  });

  it("خطای انتقال غیرمجاز سرور (409) به فارسی نمایش داده می‌شود", async () => {
    mockApi({
      "GET /orders/12": () => ({ status: 200, body: { ...baseOrder, status: "draft", actions: ["edit", "submit"] } }),
      "POST /orders/12/submit": () => ({ status: 409, body: { code: "invalid_transition", message: "انتقال سفارش از «در انتظار تأیید» به «در انتظار تأیید» مجاز نیست." } }),
    });
    renderDetail();
    await userEvent.click(await screen.findByRole("button", { name: "ارسال برای تأیید" }));
    await userEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText(/مجاز نیست/)).toBeInTheDocument();
  });
});

describe("فهرست سفارش‌ها", () => {
  it("سفارش‌ها را با وضعیت فارسی نشان می‌دهد و فیلتر وضعیت را به API می‌فرستد", async () => {
    const calls = mockApi({
      "GET /orders": () => ({
        status: 200,
        body: { items: [{ id: 12, customer_id: 1, customer_name: "علی رضایی", status: "approved", due_date: "2026-12-20", total_price: 20_000_000, items_count: 2, created_at: "2026-12-01T08:00:00Z" }], total: 1, limit: 10, offset: 0 },
      }),
    });
    render(<MemoryRouter><OrdersPage /></MemoryRouter>);
    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    expect(screen.getByText("تأییدشده", { selector: ".badge" })).toBeInTheDocument();
    expect(screen.getByText("۲۰٬۰۰۰٬۰۰۰ ریال")).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText("وضعیت سفارش"), "draft");
    await waitFor(() => expect(calls.some((c) => c.query.get("status") === "draft")).toBe(true));
  });
});

describe("فرم سفارش", () => {
  it("فیلدهای ضروری قبل از ارسال کنترل می‌شود", async () => {
    const calls = mockApi({
      "GET /customers": () => ({ status: 200, body: { items: [{ id: 1, name: "علی", phone: null, address: null, is_active: true }], total: 1, limit: 200, offset: 0 } }),
      "GET /products": () => ({ status: 200, body: { items: [{ id: 1, name: "کت", description: null, is_active: true }], total: 1, limit: 200, offset: 0 } }),
    });
    render(<MemoryRouter initialEntries={["/orders/new"]}><Routes><Route path="/orders/new" element={<OrderFormPage />} /></Routes></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "ثبت سفارش" }));
    expect(await screen.findByText("مشتری را انتخاب کنید.")).toBeInTheDocument();
    expect(screen.getByText("موعد تحویل را انتخاب کنید.")).toBeInTheDocument();
    expect(screen.getByText("نوع محصول را انتخاب کنید.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});

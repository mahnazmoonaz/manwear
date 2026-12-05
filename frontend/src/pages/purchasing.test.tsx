import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { vi } from "vitest";
import type { Needs, OrderDetail, PurchaseOrder, PurchaseRequest } from "../api/types";
import { OrderDetailPage } from "./OrderDetailPage";
import { PurchaseOrderDetailPage } from "./PurchaseOrderDetailPage";
import { PurchasingPage } from "./PurchasingPage";

let perms: string[] = ["purchase:read", "purchase:request"];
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
beforeEach(() => { perms = ["purchase:read", "purchase:request"]; });
afterEach(() => vi.unstubAllGlobals());

const request: PurchaseRequest = {
  id: 3, order_id: 12, status: "requested", created_at: "2026-12-03T08:00:00Z", purchase_order_id: null,
  items: [{ material_id: 1, material_name: "پارچه", unit: "متر", qty: 12.05 }, { material_id: 2, material_name: "دکمه", unit: "عدد", qty: 84 }],
};
const po = (over: Partial<PurchaseOrder> = {}): PurchaseOrder => ({
  id: 5, request_id: 3, order_id: 12, supplier_id: 1, supplier_name: "پارچه‌فروشی نور", status: "approved", approved_by: 1,
  approved_at: "2026-12-03T09:00:00Z", created_at: "2026-12-03T08:30:00Z", total_amount: 1_289_000, received_amount: 0,
  items: [
    { id: 11, material_id: 1, material_name: "پارچه", unit: "متر", qty: 12.05, unit_price: 100_000, received_qty: 0, remaining_qty: 12.05, line_total: 1_205_000 },
    { id: 12, material_id: 2, material_name: "دکمه", unit: "عدد", qty: 84, unit_price: 1_000, received_qty: 0, remaining_qty: 84, line_total: 84_000 },
  ],
  actions: ["receive"], ...over,
});
const page = <T,>(items: T[]) => ({ items, total: items.length, limit: 10, offset: 0 });

describe("صفحهٔ خرید", () => {
  it("درخواست‌ها را با مواد نشان می‌دهد و سفارش خرید را با تأمین‌کننده و قیمت می‌فرستد", async () => {
    const calls = mockApi({
      "GET /purchase-requests": () => ({ status: 200, body: page([request]) }),
      "GET /suppliers": () => ({ status: 200, body: page([{ id: 1, name: "پارچه‌فروشی نور", phone: null, address: null, is_active: true }]) }),
      "POST /purchase-orders": () => ({ status: 201, body: po({ status: "requested", actions: ["approve"] }) }),
      "GET /purchase-orders/5": () => ({ status: 200, body: po({ status: "requested", actions: ["approve"] }) }),
    });
    render(
      <MemoryRouter initialEntries={["/purchasing"]}>
        <Routes>
          <Route path="/purchasing" element={<PurchasingPage />} />
          <Route path="/purchasing/orders/:id" element={<PurchaseOrderDetailPage />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(await screen.findByText(/پارچه ۱۲٫۰۵ متر، دکمه ۸۴ عدد/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "ثبت سفارش خرید" }));
    const dlg = await screen.findByRole("dialog");

    // بدون انتخاب تأمین‌کننده و قیمت ارسال نمی‌شود
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت سفارش خرید" }));
    expect(await within(dlg).findByText("تأمین‌کننده را انتخاب کنید.")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.selectOptions(await within(dlg).findByLabelText(/تأمین‌کننده/), "1");
    const priceFields = within(dlg).getAllByLabelText("قیمت واحد (ریال)");
    await userEvent.type(priceFields[0], "۱۰۰۰۰۰");
    await userEvent.type(priceFields[1], "۱۰۰۰");
    // مقدار کمتر از درخواست رد می‌شود
    const qty = within(dlg).getByLabelText(/پارچه: مقدار/);
    await userEvent.clear(qty);
    await userEvent.type(qty, "5");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت سفارش خرید" }));
    expect(await within(dlg).findByText(/حداقل ۱۲٫۰۵ متر/)).toBeInTheDocument();
    await userEvent.clear(qty);
    await userEvent.type(qty, "12.05");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت سفارش خرید" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      request_id: 3, supplier_id: 1,
      items: [{ material_id: 1, qty: 12.05, unit_price: 100000 }, { material_id: 2, qty: 84, unit_price: 1000 }],
    }));
    expect(await screen.findByText(/سفارش خرید شمارهٔ ۵/)).toBeInTheDocument();
  });

  it("بدون مجوز ثبت درخواست، دکمهٔ سفارش خرید نیست", async () => {
    perms = ["purchase:read"];
    mockApi({ "GET /purchase-requests": () => ({ status: 200, body: page([request]) }) });
    render(<MemoryRouter><PurchasingPage /></MemoryRouter>);
    await screen.findByText(/پارچه ۱۲٫۰۵ متر/);
    expect(screen.queryByRole("button", { name: "ثبت سفارش خرید" })).toBeNull();
  });
});

describe("صفحهٔ سفارش خرید", () => {
  const renderPo = () =>
    render(<MemoryRouter initialEntries={["/purchasing/orders/5"]}><Routes><Route path="/purchasing/orders/:id" element={<PurchaseOrderDetailPage />} /></Routes></MemoryRouter>);

  it("فقط دکمه‌های مجاز سرور را نشان می‌دهد", async () => {
    mockApi({ "GET /purchase-orders/5": () => ({ status: 200, body: po({ status: "requested", actions: ["approve"] }) }) });
    renderPo();
    expect(await screen.findByRole("button", { name: "تأیید سفارش خرید" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "دریافت کالا" })).toBeNull();
    expect(screen.getByText("درخواست‌شده", { selector: "li" })).toHaveAttribute("aria-current", "step");
  });

  it("تأیید سفارش خرید با پیش‌نمایش مبلغ", async () => {
    const calls = mockApi({
      "GET /purchase-orders/5": () => ({ status: 200, body: po({ status: "requested", actions: ["approve"] }) }),
      "POST /purchase-orders/5/approve": () => ({ status: 200, body: po() }),
    });
    renderPo();
    await userEvent.click(await screen.findByRole("button", { name: "تأیید سفارش خرید" }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/۱٬۲۸۹٬۰۰۰ ریال/)).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole("button", { name: "تأیید" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/purchase-orders/5/approve" && c.method === "POST")).toBe(true));
    expect(await screen.findByRole("button", { name: "دریافت کالا" })).toBeInTheDocument();
  });

  it("دریافت جزئی: فقط اقلام واردشده ارسال می‌شود و بیش از باقی‌مانده رد می‌شود", async () => {
    const calls = mockApi({
      "GET /purchase-orders/5": () => ({ status: 200, body: po() }),
      "POST /purchase-orders/5/receive": () => ({
        status: 200,
        body: po({ status: "partially_received", received_amount: 500_000, items: [{ ...po().items[0], received_qty: 5, remaining_qty: 7.05 }, po().items[1]] }),
      }),
    });
    renderPo();
    await userEvent.click(await screen.findByRole("button", { name: "دریافت کالا" }));
    const dlg = await screen.findByRole("dialog");
    const [fabric, button] = [within(dlg).getByLabelText(/پارچه/), within(dlg).getByLabelText(/دکمه/)];
    await userEvent.clear(fabric);
    await userEvent.type(fabric, "13");
    await userEvent.clear(button);
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت دریافت" }));
    expect(await within(dlg).findByText(/بیشتر از باقی‌ماندهٔ سفارش است/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.clear(fabric);
    await userEvent.type(fabric, "۵");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت دریافت" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ items: [{ item_id: 11, qty: 5 }] }));
    expect(await screen.findByText(/بدهی تأمین‌کننده/)).toBeInTheDocument();
    expect(screen.getByText("دریافت جزئی", { selector: ".badge" })).toBeInTheDocument();
  });

  it("خطای دریافت بیش از سفارش از سرور به فارسی نمایش داده می‌شود", async () => {
    mockApi({
      "GET /purchase-orders/5": () => ({ status: 200, body: po() }),
      "POST /purchase-orders/5/receive": () => ({ status: 409, body: { code: "over_receipt", message: "مقدار دریافتی «پارچه» بیشتر از باقی‌ماندهٔ سفارش است." } }),
    });
    renderPo();
    await userEvent.click(await screen.findByRole("button", { name: "دریافت کالا" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت دریافت" }));
    expect(await within(dlg).findByText(/مقدار دریافتی «پارچه» بیشتر از باقی‌ماندهٔ سفارش است/)).toBeInTheDocument();
  });
});

describe("درخواست خرید در صفحهٔ سفارش", () => {
  const order: OrderDetail = {
    id: 12, customer_id: 1, customer_name: "علی", status: "waiting_purchase", due_date: "2026-12-20", total_price: 1000,
    price_approved_by: 1, price_approved_at: "2026-12-01T09:00:00Z", note: null, created_at: "2026-12-01T08:00:00Z", created_by: 2,
    items: [], actions: ["request_purchase", "cancel"], next_statuses: ["materials_allocated", "cancelled"],
  };
  const needs: Needs = {
    order_id: 12, status: "waiting_purchase", sufficient: false, has_reservation: false,
    lines: [{ material_id: 1, material_name: "پارچه", unit: "متر", required: 22.05, issued: 0, remaining: 22.05, stock: 10, reserved_by_others: 0, available: 10, shortfall: 12.05 }],
  };

  it("دکمهٔ ثبت درخواست خرید، درخواست را می‌سازد و در فهرست نشان می‌دهد", async () => {
    perms = ["stock:read", "purchase:read", "purchase:request"];
    let created = false;
    const calls = mockApi({
      "GET /orders/12": () => ({ status: 200, body: order }),
      "GET /orders/12/material-needs": () => ({ status: 200, body: needs }),
      "GET /purchase-requests": () => ({ status: 200, body: page(created ? [request] : []) }),
      "POST /purchase-requests": () => { created = true; return { status: 201, body: request }; },
    });
    render(<MemoryRouter initialEntries={["/orders/12"]}><Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "ثبت درخواست خرید" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ order_id: 12 }));
    expect(await screen.findByText(/درخواست خرید ۳ — درخواست‌شده/)).toBeInTheDocument();
  });

  it("بدون action مجاز سرور دکمهٔ درخواست خرید نیست", async () => {
    perms = ["stock:read", "purchase:read"];
    mockApi({
      "GET /orders/12": () => ({ status: 200, body: { ...order, actions: ["cancel"] } }),
      "GET /orders/12/material-needs": () => ({ status: 200, body: needs }),
      "GET /purchase-requests": () => ({ status: 200, body: page([]) }),
    });
    render(<MemoryRouter initialEntries={["/orders/12"]}><Routes><Route path="/orders/:id" element={<OrderDetailPage />} /></Routes></MemoryRouter>);
    await screen.findByText(/کسری دارد/);
    expect(screen.queryByRole("button", { name: "ثبت درخواست خرید" })).toBeNull();
  });
});

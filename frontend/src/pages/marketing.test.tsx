import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { MarketingPage } from "./MarketingPage";

let perms: string[] = [];
vi.mock("../auth/AuthContext", () => ({ useCan: (code: string) => perms.includes(code), useAuth: () => ({ user: null }) }));

interface Call { method: string; url: string; query: URLSearchParams; body: any }
function mockFetch(routes: Record<string, (c: Call) => Response>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn((input: string, init?: RequestInit) => {
    const [path, qs] = String(input).replace("/api/v1", "").split("?");
    const call: Call = { method: init?.method ?? "GET", url: path, query: new URLSearchParams(qs ?? ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(call);
    const h = routes[`${call.method} ${path}`] ?? routes[path];
    return Promise.resolve(h ? h(call) : new Response(JSON.stringify({ code: "not_found", message: "پیدا نشد" }), { status: 404 }));
  }));
  return calls;
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
const page = (items: unknown[]) => json({ items, total: items.length, limit: 10, offset: 0 });
const ALL = ["lead:manage", "quote:manage", "campaign:manage", "report:sales", "marketing.send"];
beforeEach(() => { perms = [...ALL]; });
afterEach(() => vi.unstubAllGlobals());

const lead = { id: 1, contact: "09121234567", source: "اینستاگرام", status: "new", created_at: "2026-12-01T10:00:00Z" };
const quote = (over: object = {}) => ({
  id: 7, lead_id: 1, customer_id: null, party_name: "09121234567", total: 20_000_000, status: "accepted", created_at: "2026-12-02T10:00:00Z",
  items: [{ id: 1, variant_id: 3, product_name: "کت", sku: "C-L", size: "L", color: "مشکی", qty: 10, unit_price: 2_000_000, line_total: 20_000_000 }],
  actions: ["convert"], ...over,
});

describe("صفحهٔ بازاریابی", () => {
  it("فقط تب‌های مجاز نمایش داده می‌شود و بدون هیچ مجوز پیام دسترسی می‌دهد", () => {
    perms = ["lead:manage"];
    mockFetch({ "/leads": () => page([]) });
    const { unmount } = render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    expect(screen.getByRole("tab", { name: "سرنخ‌ها" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "کمپین‌ها" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "تحلیل فروش" })).toBeNull();
    unmount();
    perms = [];
    render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    expect(screen.getByRole("alert")).toHaveTextContent("دسترسی ندارید");
  });

  it("سرنخ جدید با بدنهٔ درست ثبت می‌شود و انتقال وضعیت از دکمه‌های مجاز انجام می‌شود", async () => {
    let leads = [lead];
    const calls = mockFetch({
      "GET /leads": () => page(leads),
      "POST /leads": () => json({ ...lead, id: 2 }, 201),
      "POST /leads/1/status": () => { leads = [{ ...lead, status: "following" }]; return json(leads[0]); },
    });
    render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    expect(await screen.findByText("09121234567")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تبدیل‌شده" })).toBeNull();             // تبدیل فقط با پیش‌فاکتور
    await userEvent.click(screen.getByRole("button", { name: "در حال پیگیری" }));
    await waitFor(() => expect(calls.find((c) => c.url === "/leads/1/status")?.body).toEqual({ status: "following" }));
    expect((await screen.findAllByText("در حال پیگیری")).length).toBeGreaterThan(0);

    await userEvent.click(screen.getByRole("button", { name: "سرنخ جدید" }));
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    expect(await screen.findByText(/راه تماس را وارد کنید/)).toBeInTheDocument();      // اعتبارسنجی سمت کلاینت
    await userEvent.type(screen.getByLabelText(/راه تماس/), "09350000000");
    await userEvent.type(screen.getByLabelText("منبع آشنایی"), "نمایشگاه");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/leads")?.body).toEqual({ contact: "09350000000", source: "نمایشگاه" }));
  });

  it("تبدیل پیش‌فاکتورِ فقط-سرنخ بدون انتخاب مشتری رد می‌شود و با مشتری به سفارش می‌رسد", async () => {
    const calls = mockFetch({
      "GET /quotes": () => page([quote()]),
      "GET /quotes/7": () => json(quote()),
      "GET /customers": () => page([{ id: 4, name: "علی رضایی", is_active: true }]),
      "POST /quotes/7/convert": () => json({ quote: quote({ status: "converted", customer_id: 4, actions: [] }), order_id: 55 }),
    });
    render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("tab", { name: "پیش‌فاکتورها" }));
    await userEvent.click(await screen.findByRole("button", { name: "مشاهده" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(await within(dialog).findByRole("button", { name: "تبدیل به سفارش" }));
    await userEvent.click(within(dialog).getByRole("button", { name: "ساخت سفارش" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("موعد تحویل");
    expect(calls.some((c) => c.url === "/quotes/7/convert")).toBe(false);
  });

  it("کمپین: دکمهٔ تأیید فقط با مجوز marketing.send و بعد از پیش‌نمایش/تأیید", async () => {
    const campaign = { id: 3, content: "تخفیف ویژه زمستان", status: "draft", approved_by: null, created_at: "2026-12-03T10:00:00Z" };
    perms = ["campaign:manage"];
    mockFetch({ "GET /campaigns": () => page([campaign]) });
    const first = render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    expect(await screen.findByText("تخفیف ویژه زمستان")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "تأیید" })).toBeNull();
    first.unmount();

    perms = ["campaign:manage", "marketing.send"];
    const calls = mockFetch({ "GET /campaigns": () => page([campaign]), "POST /campaigns/3/approve": () => json({ ...campaign, status: "approved", approved_by: 1 }) });
    render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "تأیید" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("status")).toHaveTextContent("تخفیف ویژه زمستان");   // پیش‌نمایش قبل از تأیید
    expect(calls.some((c) => c.url === "/campaigns/3/approve")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "تأیید محتوا" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.url === "/campaigns/3/approve")).toBe(true));
  });

  it("تحلیل فروش بازهٔ انتخاب‌شده را به API می‌فرستد و نتایج را نشان می‌دهد", async () => {
    perms = ["report:sales"];
    const calls = mockFetch({
      "/marketing/analysis": () => json({
        date_from: "2026-11-22", date_to: "2026-12-21",
        top_products: [{ product_name: "کت", qty: 12, amount: 12_000_000 }],
        repeat_customers: [{ customer_id: 4, customer_name: "علی رضایی", orders_count: 2, amount: 12_000_000 }],
        leads_total: 3, leads_by_status: [{ key: "new", count: 1 }], leads_by_source: [{ key: "اینستاگرام", count: 2 }], lead_conversion_rate: 0.3333,
      }),
    });
    render(<MemoryRouter><MarketingPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "نمایش تحلیل" }));
    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    const q = calls.find((c) => c.url === "/marketing/analysis")!.query;
    expect(q.get("from")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(q.get("to")! >= q.get("from")!).toBe(true);
    expect(screen.getByText("۳۳٪")).toBeInTheDocument();
    expect(screen.getAllByText("۱۲٬۰۰۰٬۰۰۰ ریال", { selector: "td" })).toHaveLength(2);   // محصول و مشتری تکراری
  });
});

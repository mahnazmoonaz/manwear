import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { ReportsPage } from "./ReportsPage";

let perms: string[] = ["report:sales", "report:production", "report:inventory"];
vi.mock("../auth/AuthContext", () => ({ useCan: (code: string) => perms.includes(code), useAuth: () => ({ user: null }) }));

interface Call { url: string; query: URLSearchParams }
function mockFetch(routes: Record<string, () => Response>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) => {
      const [path, qs] = String(input).replace("/api/v1", "").split("?");
      calls.push({ url: path, query: new URLSearchParams(qs ?? "") });
      const h = routes[path];
      return Promise.resolve(h ? h() : new Response(JSON.stringify({ code: "not_found", message: "پیدا نشد" }), { status: 404 }));
    }),
  );
  return calls;
}
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
beforeEach(() => { perms = ["report:sales", "report:production", "report:inventory"]; });
afterEach(() => vi.unstubAllGlobals());

const sales = {
  date_from: "2026-11-22", date_to: "2026-12-21",
  summary: { orders_count: 2, delivered_qty: 14, sales_amount: 14_000_000, received_amount: 5_000_000 },
  rows: [{ order_id: 5, customer_name: "علی رضایی", delivered_date: "2026-11-30", delivered_date_jalali: "1405/09/09", qty: 10, amount: 10_000_000 }],
  by_product: [{ product_name: "کت", qty: 14, amount: 14_000_000 }],
};

describe("صفحهٔ گزارش‌ها", () => {
  it("بازهٔ پیش‌فرض ماه جاری را به API می‌فرستد و فروش را با تفکیک محصول نشان می‌دهد", async () => {
    const calls = mockFetch({ "/reports/sales": () => json(sales) });
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "نمایش گزارش" }));
    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    const q = calls.find((c) => c.url === "/reports/sales")!.query;
    expect(q.get("from")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(q.get("to")! >= q.get("from")!).toBe(true);
    expect(screen.getByText("۱۴٬۰۰۰٬۰۰۰ ریال", { selector: "b" })).toBeInTheDocument();     // فروش
    expect(screen.getByText("۱۴۰۵/۰۹/۰۹")).toBeInTheDocument();
    expect(screen.getByText("به تفکیک محصول")).toBeInTheDocument();
  });

  it("فقط تب‌های مجاز نمایش داده می‌شود؛ بدون هیچ مجوز پیام می‌دهد", async () => {
    perms = ["report:sales"];
    mockFetch({});
    const { unmount } = render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    expect(screen.getByRole("tab", { name: "فروش" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "تولید" })).toBeNull();
    expect(screen.queryByRole("tab", { name: "انبار" })).toBeNull();
    unmount();
    perms = [];
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    expect(screen.getByRole("alert")).toHaveTextContent("دسترسی ندارید");
  });

  it("گزارش تولید و انبار با ستون‌های خودشان", async () => {
    mockFetch({
      "/reports/production": () => json({
        date_from: "2026-11-22", date_to: "2026-12-21",
        summary: { runs_started: 2, completed_runs: 1, finished_goods: 13, qc_pass: 1, qc_fail: 1, processed: 56, defective: 2, scrap: 2, waste_rate: 0.0714 },
        rows: [{ code: "cutting", name: "برش", good: 14, defective: 1, scrap: 1, processed: 16, waste_rate: 0.125 }],
      }),
      "/reports/inventory": () => json({
        date_from: "2026-11-22", date_to: "2026-12-21", summary: { materials_count: 1, below_min_count: 1, receipts_value: 1_200_000 },
        rows: [{ material_id: 1, name: "پارچه", unit: "متر", opening: 0, receipts: 10, issues: 4, returns: 0, adjustments: 0, closing: 6, min_stock: 10, below_min: true, receipts_value: 1_200_000 }],
      }),
    });
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("tab", { name: "تولید" }));
    await userEvent.click(screen.getByRole("button", { name: "نمایش گزارش" }));
    expect(await screen.findByText("برش")).toBeInTheDocument();
    expect(screen.getByText("۱۲٫۵٪")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("tab", { name: "انبار" }));
    expect(screen.queryByText("برش")).toBeNull();                                  // با عوض شدن نوع، نتیجهٔ قبلی پاک می‌شود
    await userEvent.click(screen.getByRole("button", { name: "نمایش گزارش" }));
    expect(await screen.findByText("زیر حداقل")).toBeInTheDocument();
    expect(screen.getByText("پایان بازه")).toBeInTheDocument();
  });

  it("خروجی Excel و CSV با همان بازه و قالب دانلود می‌شود", async () => {
    const calls = mockFetch({
      "/reports/sales": () => new Response("x", { status: 200, headers: { "Content-Disposition": 'attachment; filename="sales_2026-11-22_2026-12-21.xlsx"' } }),
    });
    const created = vi.fn(() => "blob:fake");
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: created, revokeObjectURL: vi.fn() }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "خروجی Excel" }));
    await waitFor(() => expect(click).toHaveBeenCalledTimes(1));
    await userEvent.click(screen.getByRole("button", { name: "خروجی CSV" }));
    await waitFor(() => expect(click).toHaveBeenCalledTimes(2));
    expect(calls.map((c) => c.query.get("format"))).toEqual(["xlsx", "csv"]);
    expect(calls[0].query.get("from")).toBe(calls[1].query.get("from"));
    click.mockRestore();
  });

  it("خطای سرور (مثلاً بازهٔ نامعتبر) به فارسی نمایش داده می‌شود", async () => {
    mockFetch({ "/reports/sales": () => json({ code: "range_too_long", message: "بازهٔ گزارش نباید بیشتر از ۳۶۶ روز باشد." }, 422) });
    render(<MemoryRouter><ReportsPage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("button", { name: "نمایش گزارش" }));
    expect(await screen.findByText(/بازهٔ گزارش نباید بیشتر از ۳۶۶ روز باشد/)).toBeInTheDocument();
    expect(screen.queryByText("علی رضایی")).toBeNull();
  });
});

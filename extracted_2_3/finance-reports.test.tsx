import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { ClosePreview, FinanceReport, Period } from "../api/financeReports";
import { FinancePage } from "./FinancePage";

let perms: string[] = ["finance:entry", "report:finance", "finance.close_period"];
vi.mock("../auth/AuthContext", () => ({ useCan: (code: string) => perms.includes(code), useAuth: () => ({ user: null }) }));

interface Call { url: string; method: string; query: URLSearchParams }
function mockApi(routes: Record<string, () => { status: number; body: unknown }>) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string, init?: RequestInit) => {
      const [path, qs] = String(input).replace("/api/v1", "").split("?");
      const method = init?.method ?? "GET";
      calls.push({ url: path, method, query: new URLSearchParams(qs ?? "") });
      const h = routes[`${method} ${path}`] ?? (path === "/finance/entries" ? () => ({ status: 200, body: { items: [], total: 0, limit: 10, offset: 0 } }) : undefined);
      const r = h ? h() : { status: 404, body: { code: "not_found", message: "پیدا نشد" } };
      return Promise.resolve(new Response(JSON.stringify(r.body), { status: r.status, headers: { "Content-Type": "application/json" } }));
    }),
  );
  return calls;
}
beforeEach(() => { perms = ["finance:entry", "report:finance", "finance.close_period"]; });
afterEach(() => vi.unstubAllGlobals());

const summary = { sales: 1_500_000, expenses: 400_000, profit: 1_100_000, cash_in: 400_000, cash_out: 200_000, net_cash: 200_000, receivables: 1_100_000, payables: 100_000, draft_count: 1, draft_amount: 777 };
const report: FinanceReport = {
  date_from: "2026-11-22", date_to: "2026-12-21", as_of: "2026-12-21", basis: "سندهای مالی تأییدشده.", summary,
  sales_by_customer: [{ party_id: 1, name: "علی رضایی", amount: 1_000_000 }], expenses_by_supplier: [], receivable_accounts: [], payable_accounts: [],
};
const period = (over: Partial<Period> = {}): Period => ({ id: 3, start_date: "2026-11-01", end_date: "2026-11-30", start_jalali: "1405/08/10", end_jalali: "1405/09/09", status: "open", created_at: "2026-12-01T08:00:00Z", actions: ["close"], ...over });
const preview = (over: Partial<ClosePreview> = {}): ClosePreview => ({ period: period(), summary, effective_count: 5, draft_count: 0, draft_amount: 0, can_close: true, blockers: [], ...over });

describe("گزارش مالی", () => {
  it("بازهٔ انتخاب‌شده را به API می‌فرستد و خلاصه و هشدار پیش‌نویس را نشان می‌دهد", async () => {
    const calls = mockApi({ "GET /finance/reports/summary": () => ({ status: 200, body: report }) });
    render(<MemoryRouter><FinancePage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("tab", { name: "گزارش‌ها" }));
    await userEvent.click(screen.getByRole("button", { name: "نمایش گزارش" }));
    expect(await screen.findByText("علی رضایی")).toBeInTheDocument();
    expect(screen.getByText("۱٬۱۰۰٬۰۰۰ ریال", { selector: "b" })).toBeInTheDocument();
    expect(screen.getByText(/۱ سند پیش‌نویس/)).toBeInTheDocument();
    const q = calls.find((c) => c.url === "/finance/reports/summary")!.query;
    expect(q.get("from")).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });
});

describe("دوره‌های حسابداری", () => {
  it("بستن با پیش‌نمایش: مانع پیش‌نویس دکمه را غیرفعال می‌کند", async () => {
    mockApi({
      "GET /finance/periods": () => ({ status: 200, body: [period()] }),
      "GET /finance/periods/3/close-preview": () => ({ status: 200, body: preview({ can_close: false, draft_count: 2, blockers: [{ code: "draft_entries_exist", message: "۲ سند پیش‌نویس در این بازه هست." }] }) }),
    });
    render(<MemoryRouter><FinancePage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("tab", { name: "دوره‌ها" }));
    await userEvent.click(await screen.findByRole("button", { name: "بستن دوره" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText(/۲ سند پیش‌نویس در این بازه هست/)).toBeInTheDocument();
    expect(within(dlg).getByRole("button", { name: "بستن دوره" })).toBeDisabled();
  });

  it("بستن موفق POST می‌فرستد", async () => {
    const calls = mockApi({
      "GET /finance/periods": () => ({ status: 200, body: [period()] }),
      "GET /finance/periods/3/close-preview": () => ({ status: 200, body: preview() }),
      "POST /finance/periods/3/close": () => ({ status: 200, body: period({ status: "closed", actions: [] }) }),
    });
    render(<MemoryRouter><FinancePage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("tab", { name: "دوره‌ها" }));
    await userEvent.click(await screen.findByRole("button", { name: "بستن دوره" }));
    const dlg = await screen.findByRole("dialog");
    await waitFor(() => expect(within(dlg).getByRole("button", { name: "بستن دوره" })).toBeEnabled());
    await userEvent.click(within(dlg).getByRole("button", { name: "بستن دوره" }));
    await waitFor(() => expect(calls.some((c) => c.url === "/finance/periods/3/close" && c.method === "POST")).toBe(true));
  });

  it("بدون مجوز بستن، دکمهٔ دورهٔ جدید و بستن نیست", async () => {
    perms = ["finance:entry", "report:finance"];
    mockApi({ "GET /finance/periods": () => ({ status: 200, body: [period({ actions: [] })] }) });
    render(<MemoryRouter><FinancePage /></MemoryRouter>);
    await userEvent.click(screen.getByRole("tab", { name: "دوره‌ها" }));
    await screen.findByText("باز", { selector: ".badge" });
    expect(screen.queryByRole("button", { name: "دورهٔ جدید" })).toBeNull();
    expect(screen.queryByRole("button", { name: "بستن دوره" })).toBeNull();
  });
});

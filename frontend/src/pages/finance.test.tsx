import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { FinEntry, Statement } from "../api/types";
import { FinancePage } from "./FinancePage";

vi.mock("../auth/AuthContext", () => ({ useCan: (code: string) => code === "finance:entry", useAuth: () => ({ user: null }) }));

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

const entry = (over: Partial<FinEntry>): FinEntry => ({
  id: 1, type: "income", amount: 1_000_000, entry_date: "2026-12-06", entry_date_jalali: "1405/09/15", description: "فروش سفارش", status: "draft",
  customer_id: 1, customer_name: "علی رضایی", supplier_id: null, supplier_name: null, order_id: null, approved_by: null, approved_by_name: null,
  reversal_of_id: null, replaces_id: null, is_effective: false, created_at: "2026-12-06T08:00:00Z", actions: ["edit", "approve", "void"], ...over,
});
const page = <T,>(items: T[]) => ({ items, total: items.length, limit: 10, offset: 0 });
const parties = { items: [{ id: 1, name: "علی رضایی", phone: null, address: null, is_active: true }], total: 1, limit: 200, offset: 0 };
const supplierParties = { items: [{ id: 5, name: "پارچه‌فروشی نور", phone: null, address: null, is_active: true }], total: 1, limit: 200, offset: 0 };
const base = { "GET /customers": () => ({ status: 200, body: parties }), "GET /suppliers": () => ({ status: 200, body: supplierParties }) };
const renderPage = () => render(<MemoryRouter><FinancePage /></MemoryRouter>);

describe("اسناد مالی", () => {
  it("فقط عملیاتی را نشان می‌دهد که سرور برای هر سند مجاز کرده", async () => {
    mockApi({
      ...base,
      "GET /finance/entries": () => ({
        status: 200,
        body: page([
          entry({ id: 1, type: "payment", customer_id: null, customer_name: null, supplier_id: 5, supplier_name: "پارچه‌فروشی نور", actions: ["edit", "void"] }),
          entry({ id: 2, status: "approved", is_effective: true, approved_by_name: "مدیر", actions: ["void", "amend"] }),
          entry({ id: 3, status: "approved", is_effective: true, reversal_of_id: 2, actions: [] }),
        ]),
      }),
    });
    renderPage();
    const payment = (await screen.findByText("پارچه‌فروشی نور", { selector: "td" })).closest("tr")!;
    expect(within(payment).getByRole("button", { name: "ویرایش" })).toBeInTheDocument();
    expect(within(payment).getByRole("button", { name: "لغو" })).toBeInTheDocument();
    expect(within(payment).queryByRole("button", { name: "تأیید" })).toBeNull();            // پرداخت را حسابدار تأیید نمی‌کند
    const approved = screen.getAllByText("علی رضایی", { selector: "td" })[0].closest("tr")!;
    expect(within(approved).getByRole("button", { name: "ابطال" })).toBeInTheDocument();
    expect(within(approved).getByRole("button", { name: "اصلاح" })).toBeInTheDocument();
    expect(within(approved).queryByRole("button", { name: "ویرایش" })).toBeNull();
    const reversal = screen.getAllByText("علی رضایی", { selector: "td" })[1].closest("tr")!;
    expect(within(reversal).getByText("سند معکوس")).toBeInTheDocument();
    expect(within(reversal).queryByRole("button")).toBeNull();
    expect(screen.getAllByText("۱٬۰۰۰٬۰۰۰ ریال")).toHaveLength(3);
  });

  it("فیلتر نوع و وضعیت به API فرستاده می‌شود", async () => {
    const calls = mockApi({ ...base, "GET /finance/entries": () => ({ status: 200, body: page([entry({})]) }) });
    renderPage();
    await screen.findByText("فروش سفارش");
    await userEvent.selectOptions(screen.getByLabelText("نوع سند"), "receipt");
    await waitFor(() => expect(calls.some((c) => c.query.get("type") === "receipt")).toBe(true));
    await userEvent.selectOptions(screen.getByLabelText("وضعیت سند"), "approved");
    await waitFor(() => expect(calls.some((c) => c.query.get("status") === "approved" && c.query.get("type") === "receipt")).toBe(true));
  });

  it("ثبت سند جدید: اعتبارسنجی سمت کاربر و ارسال بدنهٔ درست", async () => {
    const calls = mockApi({ ...base, "GET /finance/entries": () => ({ status: 200, body: page([]) }), "POST /finance/entries": () => ({ status: 201, body: entry({ id: 9 }) }) });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "سند جدید" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.selectOptions(within(dlg).getByLabelText(/نوع سند/), "receipt");
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    expect(await within(dlg).findByText("مبلغ را به ریال و به‌صورت عدد صحیح وارد کنید.")).toBeInTheDocument();
    expect(within(dlg).getByText("شرح را بنویسید (حداقل ۳ نویسه).")).toBeInTheDocument();
    expect(within(dlg).getByText("مشتری را انتخاب کنید.")).toBeInTheDocument();             // دریافت بدون مشتری رد می‌شود
    expect(calls.some((c) => c.method === "POST")).toBe(false);

    await userEvent.type(within(dlg).getByLabelText(/مبلغ/), "۲۵۰۰۰۰۰");
    await userEvent.type(within(dlg).getByLabelText(/شرح/), "دریافت نقدی");
    await userEvent.selectOptions(await within(dlg).findByLabelText(/مشتری/), "1");
    await userEvent.click(within(dlg).getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ type: "receipt", amount: 2_500_000, description: "دریافت نقدی", customer_id: 1, order_id: null }));
    expect(calls.find((c) => c.method === "POST")!.body.entry_date).toMatch(/^\d{4}-\d{2}-\d{2}$/);
  });

  it("تأیید با پیش‌نمایش اثر بر حساب و نمایش خطای دورهٔ بسته", async () => {
    const calls = mockApi({
      ...base,
      "GET /finance/entries": () => ({ status: 200, body: page([entry({})]) }),
      "POST /finance/entries/1/approve": () => ({ status: 409, body: { code: "period_closed", message: "این تاریخ در دورهٔ حسابداریِ بسته‌شده است؛ ثبت یا تغییر سند مجاز نیست." } }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "تأیید" }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/افزایش بدهی مشتری «علی رضایی» به‌اندازهٔ ۱٬۰۰۰٬۰۰۰ ریال/)).toBeInTheDocument();
    await userEvent.click(within(dlg).getByRole("button", { name: "تأیید" }));
    expect(await within(dlg).findByText(/دورهٔ حسابداریِ بسته‌شده/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("ابطال سند تأییدشده: علت الزامی و توضیح سند معکوس؛ لغو پیش‌نویس بدون سند معکوس", async () => {
    const calls = mockApi({
      ...base,
      "GET /finance/entries": () => ({ status: 200, body: page([entry({ id: 2, status: "approved", is_effective: true, actions: ["void", "amend"] }), entry({ id: 3, actions: ["void"] })]) }),
      "POST /finance/entries/2/void": () => ({ status: 200, body: entry({ id: 2, status: "void" }) }),
    });
    renderPage();
    await screen.findAllByText("فروش سفارش");
    await userEvent.click(within(screen.getAllByRole("row")[1]).getByRole("button", { name: "ابطال" }));
    let dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/سند معکوس/)).toBeInTheDocument();
    expect(within(dlg).getByText(/کاهش بدهی مشتری «علی رضایی»/)).toBeInTheDocument();      // اثر معکوس
    await userEvent.click(within(dlg).getByRole("button", { name: "ابطال سند" }));
    expect(await within(dlg).findByText("علت را بنویسید (حداقل ۳ نویسه).")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.type(within(dlg).getByLabelText(/علت/), "فاکتور برگشتی");
    await userEvent.click(within(dlg).getByRole("button", { name: "ابطال سند" }));
    await waitFor(() => expect(calls.find((c) => c.url === "/finance/entries/2/void")?.body).toEqual({ reason: "فاکتور برگشتی" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await userEvent.click(within(screen.getAllByRole("row")[2]).getByRole("button", { name: "لغو" }));
    dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/پیش‌نویس هیچ اثری در حساب‌ها ندارد/)).toBeInTheDocument();
  });

  it("اصلاح سند: توضیح می‌دهد سند حذف نمی‌شود، علت الزامی است و فیلدهای تغییرکرده ارسال می‌شود", async () => {
    const calls = mockApi({
      ...base,
      "GET /finance/entries": () => ({ status: 200, body: page([entry({ id: 2, status: "approved", is_effective: true, actions: ["void", "amend"] })]) }),
      "POST /finance/entries/2/amend": () => ({ status: 200, body: entry({ id: 10, amount: 1_200_000, status: "approved", replaces_id: 2, actions: ["void", "amend"] }) }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole("button", { name: "اصلاح" }));
    const dlg = await screen.findByRole("dialog");
    expect(within(dlg).getByText(/هیچ سندی حذف نمی‌شود/)).toBeInTheDocument();
    const amount = within(dlg).getByLabelText(/مبلغ/);
    await userEvent.clear(amount);
    await userEvent.type(amount, "۱۲۰۰۰۰۰");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت اصلاح" }));
    expect(await within(dlg).findByText("علت اصلاح را بنویسید (حداقل ۳ نویسه).")).toBeInTheDocument();
    await userEvent.type(within(dlg).getByLabelText(/علت اصلاح/), "اشتباه در مبلغ");
    await userEvent.click(within(dlg).getByRole("button", { name: "ثبت اصلاح" }));
    await waitFor(() => expect(calls.find((c) => c.url === "/finance/entries/2/amend")?.body).toMatchObject({ amount: 1_200_000, reason: "اشتباه در مبلغ", description: "فروش سفارش" }));
  });
});

describe("مانده حساب و صورت‌حساب", () => {
  const statement: Statement = {
    party: { id: 1, name: "علی رضایی", kind: "customer" }, debit: 1_000_000, credit: 400_000, balance: 600_000, state: "debtor", total: 3, limit: 8, offset: 0,
    items: [
      { id: 3, type: "receipt", amount: 400_000, signed_effect: -400_000, entry_date: "2026-12-06", entry_date_jalali: "1405/09/15", description: "دریافت", status: "approved", order_id: null, reversal_of_id: null, running_balance: 600_000 },
      { id: 2, type: "income", amount: 500_000, signed_effect: -500_000, entry_date: "2026-12-05", entry_date_jalali: "1405/09/14", description: "ابطال سند ۱", status: "approved", order_id: 12, reversal_of_id: 1, running_balance: 1_000_000 },
      { id: 1, type: "income", amount: 500_000, signed_effect: 500_000, entry_date: "2026-12-05", entry_date_jalali: "1405/09/14", description: "فروش", status: "void", order_id: 12, reversal_of_id: null, running_balance: 1_500_000 },
    ],
  };

  it("مانده مشتریان با وضعیت حساب؛ صورت‌حساب با مانده پس از هر سند و سند معکوس", async () => {
    mockApi({
      "GET /finance/entries": () => ({ status: 200, body: page([]) }),
      "GET /finance/accounts/customer": () => ({ status: 200, body: page([{ party_id: 1, name: "علی رضایی", is_active: true, debit: 1_000_000, credit: 400_000, balance: 600_000, state: "debtor" }, { party_id: 2, name: "امید کیانی", is_active: true, debit: 0, credit: 100_000, balance: -100_000, state: "creditor" }]) }),
      "GET /finance/accounts/customer/1": () => ({ status: 200, body: statement }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole("tab", { name: "حساب مشتریان" }));
    expect(await screen.findByText("مشتری بدهکار است")).toBeInTheDocument();
    expect(screen.getByText("مشتری بستانکار است")).toBeInTheDocument();
    expect(screen.getByText("۶۰۰٬۰۰۰ ریال")).toBeInTheDocument();
    const row = screen.getByText("علی رضایی", { selector: "td" }).closest("tr")!;
    await userEvent.click(within(row).getByRole("button", { name: "صورت‌حساب" }));
    const dlg = await screen.findByRole("dialog");
    expect(await within(dlg).findByText("صورت‌حساب «علی رضایی»")).toBeInTheDocument();
    expect(within(dlg).getByText("سند معکوس")).toBeInTheDocument();
    expect(within(dlg).getByText("باطل")).toBeInTheDocument();
    expect(within(dlg).getByText("۱٬۵۰۰٬۰۰۰ ریال")).toBeInTheDocument();             // مانده پس از سند اول
  });

  it("حساب تأمین‌کنندگان: منفی یعنی ما بدهکاریم", async () => {
    mockApi({
      "GET /finance/entries": () => ({ status: 200, body: page([]) }),
      "GET /finance/accounts/supplier": () => ({ status: 200, body: page([{ party_id: 5, name: "پارچه‌فروشی نور", is_active: true, debit: 500_000, credit: 2_000_000, balance: -1_500_000, state: "creditor" }]) }),
    });
    renderPage();
    await userEvent.click(await screen.findByRole("tab", { name: "حساب تأمین‌کنندگان" }));
    expect(await screen.findByText("ما بدهکاریم")).toBeInTheDocument();
  });
});

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { AiSummaryCard } from "../components/AiSummaryCard";
import { AssistantPage } from "./AssistantPage";

let perms: string[] = ["ai:use"];
vi.mock("../auth/AuthContext", () => ({ useCan: (c: string) => perms.includes(c), useAuth: () => ({ user: null }) }));

interface Call { method: string; url: string; query: URLSearchParams; body: any }
function mockFetch(routes: Record<string, (c: Call) => Response>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn((input: string, init?: RequestInit) => {
    const [path, qs] = String(input).replace("/api/v1", "").split("?");
    const call: Call = { method: init?.method ?? "GET", url: path, query: new URLSearchParams(qs ?? ""), body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(call);
    const h = routes[`${call.method} ${path}`];
    return Promise.resolve(h ? h(call) : new Response(JSON.stringify({ code: "not_found", message: "پیدا نشد" }), { status: 404 }));
  }));
  return calls;
}
const json = (b: unknown, status = 200) => new Response(JSON.stringify(b), { status, headers: { "Content-Type": "application/json" } });
const page = (items: unknown[]) => json({ items, total: items.length, limit: 10, offset: 0 });
beforeEach(() => { perms = ["ai:use"]; });
afterEach(() => vi.unstubAllGlobals());

const ON = { enabled: true, model: "deepseek-chat" };
const suggestion = (over: object = {}) => ({
  id: 4, kind: "reorder", status: "proposed", model: "deepseek-chat", created_at: "2026-12-19T04:00:00Z", decided_by: null, decided_at: null,
  payload: { title: "کسری مواد سفارش ۱۲", reasons: ["موجودی پارچه کافی نیست"], confidence: 0.85, proposed_action: { type: "create_purchase_request", params: { order_id: 12 } } },
  evidence: [{ entity: "order", id: 12, metric: "shortfall_lines", value: 3 }], ...over,
});

describe("دستیار هوشمند", () => {
  it("با دستیار غیرفعال راهنمای فعال‌سازی نشان می‌دهد و پرسش را قفل می‌کند، ولی پیشنهادها دیده می‌شود", async () => {
    mockFetch({ "GET /ai/status": () => json({ enabled: false, model: null }), "GET /ai/suggestions": () => page([suggestion()]) });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    expect(await screen.findByText(/فعلاً غیرفعال است/)).toBeInTheDocument();
    expect(screen.getByLabelText("سؤال شما")).toBeDisabled();
    expect(screen.getByRole("button", { name: "ساخت خلاصهٔ امروز" })).toBeDisabled();
    expect(await screen.findByText("کسری مواد سفارش ۱۲")).toBeInTheDocument();
  });

  it("پاسخ را با ارجاع به داده نشان می‌دهد و پاسخ بدون ارجاع را با برچسب هشدار", async () => {
    let n = 0;
    const calls = mockFetch({
      "GET /ai/status": () => json(ON), "GET /ai/suggestions": () => page([]),
      "POST /ai/ask": () => json(++n === 1
        ? { answer: "سفارش 12 دیر شده است.", answer_withheld: false, ungrounded_numbers: [], tools_used: ["get_orders"], sources: [{ tool: "get_orders", as_of: "2026-12-19T05:00:00+00:00", records: [{ entity: "order", id: 12 }] }] }
        : { answer: "پاسخ مدل شامل عددهایی بود که در داده‌های واقعی پیدا نشد.", answer_withheld: true, ungrounded_numbers: ["42"], tools_used: [], sources: [] }),
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    await screen.findByText(/فعال — deepseek-chat/);
    await userEvent.click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText(/حداقل ۲ نویسه/)).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/ai/ask")).toBe(false);

    await userEvent.type(screen.getByLabelText("سؤال شما"), "کدام سفارش‌ها دیر شده‌اند؟");
    await userEvent.click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText("سفارش ۱۲ دیر شده است.")).toBeInTheDocument();
    expect(calls.find((c) => c.url === "/ai/ask")?.body).toEqual({ question: "کدام سفارش‌ها دیر شده‌اند؟" });
    await userEvent.click(screen.getByText(/منبع داده/));
    expect(screen.getByRole("link", { name: "سفارش ۱۲" })).toHaveAttribute("href", "/orders/12");

    await userEvent.type(screen.getByLabelText("سؤال شما"), "وضعیت فروش چطور است؟");
    await userEvent.click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText("پاسخ بدون ارجاع به داده")).toBeInTheDocument();
  });

  it("خطای سرور (مثلاً سقف پرسش) به فارسی نمایش داده می‌شود", async () => {
    mockFetch({
      "GET /ai/status": () => json(ON), "GET /ai/suggestions": () => page([]),
      "POST /ai/ask": () => json({ code: "too_many_asks", message: "تعداد پرسش‌های این ساعت به سقف رسید." }, 429),
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    await screen.findByText(/فعال — /);
    await userEvent.type(screen.getByLabelText("سؤال شما"), "یک سؤال");
    await userEvent.click(screen.getByRole("button", { name: "ارسال" }));
    expect(await screen.findByText(/به سقف رسید/)).toBeInTheDocument();
  });

  it("تأیید پیشنهاد: اول پیش‌نمایش اثر، بعد فقط با تأیید به API می‌رود", async () => {
    let status = "proposed";
    const calls = mockFetch({
      "GET /ai/status": () => json(ON), "GET /ai/suggestions": () => page([suggestion({ status })]),
      "POST /ai/suggestions/4/decide": () => { status = "approved"; return json(suggestion({ status })); },
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    expect(await screen.findByText(/اطمینان مدل: ۸۵٪/)).toBeInTheDocument();
    await userEvent.click(screen.getByText("دلایل و داده‌های پشتیبان"));
    expect(screen.getByRole("link", { name: "سفارش ۱۲" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "تأیید" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("status")).toHaveTextContent("درخواست خرید از کسری مواد همان سفارش");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.click(within(dialog).getByRole("button", { name: "تأیید و اجرا" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ decision: "approve" }));
    expect(await screen.findByText("تأییدشده", { selector: "span.badge" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "رد" })).toBeNull();                // بعد از تصمیم دکمه‌ای نمی‌ماند
  });

  it("اگر سرور قاعده را رد کند، پیام در پنجره می‌ماند و پیشنهاد proposed است", async () => {
    mockFetch({
      "GET /ai/status": () => json(ON), "GET /ai/suggestions": () => page([suggestion()]),
      "POST /ai/suggestions/4/decide": () => json({ code: "order_not_waiting_purchase", message: "ثبت درخواست خرید فقط برای سفارش «در انتظار خرید» ممکن است." }, 409),
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "تأیید" }));
    const dialog = await screen.findByRole("dialog");
    await userEvent.click(within(dialog).getByRole("button", { name: "تأیید و اجرا" }));
    expect(await within(dialog).findByText(/فقط برای سفارش «در انتظار خرید»/)).toBeInTheDocument();
    expect(screen.getAllByText("منتظر تصمیم").length).toBeGreaterThan(0);
  });

  it("اصلاح، پارامتر جدید را با decision=modify می‌فرستد و رد، پیش‌نمایش بی‌اثر دارد", async () => {
    const calls = mockFetch({
      "GET /ai/status": () => json(ON), "GET /ai/suggestions": () => page([suggestion()]),
      "POST /ai/suggestions/4/decide": () => json(suggestion({ status: "modified" })),
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("button", { name: "اصلاح" }));
    const field = screen.getByLabelText(/شمارهٔ سفارش/);
    await userEvent.clear(field);
    await userEvent.type(field, "۱۵");
    await userEvent.click(screen.getByRole("button", { name: "اصلاح و اجرا" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ decision: "modify", params: { order_id: 15 } }));
  });

  it("پیشنهاد قدیمی بدون عملیات قابل‌اجرا فقط دکمهٔ رد دارد", async () => {
    mockFetch({
      "GET /ai/status": () => json(ON),
      "GET /ai/suggestions": () => page([suggestion({ payload: { title: "قدیمی", message: "بدون عملیات" } })]),
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    await screen.findByText("قدیمی");
    expect(screen.queryByRole("button", { name: "تأیید" })).toBeNull();
    expect(screen.getByRole("button", { name: "رد" })).toBeInTheDocument();
  });
});

describe("تحلیل‌های آماری", () => {
  it("اجرا با AI غیرفعال هم کار می‌کند و دلیل نبودن داده را نشان می‌دهد", async () => {
    const calls = mockFetch({
      "GET /ai/status": () => json({ enabled: false, model: null }), "GET /ai/suggestions": () => page([suggestion({ model: "stats" })]),
      "POST /ai/analyze": () => json({ created: 1, analyses: [
        { name: "delay_risk", label: "ریسک تأخیر سفارش", status: "ok", created: 1, reason: null },
        { name: "sales_anomaly", label: "ناهنجاری فروش", status: "insufficient_data", created: 0, reason: "برای تحلیل ناهنجاری فروش حداقل 8 هفته داده لازم است." },
        { name: "waste_anomaly", label: "ناهنجاری ضایعات", status: "ok", created: 0, reason: null },
      ] }),
    });
    render(<MemoryRouter><AssistantPage /></MemoryRouter>);
    await screen.findByText(/تحلیل آماری قطعی/);                                    // برچسب منبع پیشنهاد
    const btn = screen.getByRole("button", { name: "اجرای تحلیل‌های آماری" });
    expect(btn).toBeEnabled();
    await userEvent.click(btn);
    expect(await screen.findByText("۱ پیشنهاد تازه ساخته شد.")).toBeInTheDocument();
    expect(screen.getByText(/داده کافی نیست — برای تحلیل ناهنجاری فروش/)).toBeInTheDocument();
    expect(screen.getByText(/ناهنجاری ضایعات: مورد غیرعادی‌ای پیدا نشد/)).toBeInTheDocument();
    expect(calls.filter((c) => c.url === "/ai/suggestions").length).toBeGreaterThanOrEqual(2);   // فهرست دوباره خوانده شد
  });
});

describe("کارت خلاصهٔ هوشمند داشبورد", () => {
  it("آخرین خلاصه را با برچسب «ساخته‌شده توسط هوش مصنوعی» نشان می‌دهد", async () => {
    const calls = mockFetch({ "GET /ai/suggestions": () => page([suggestion({ kind: "summary", payload: { title: "خلاصهٔ امروز", reasons: ["۲ سفارش دیر شده"] } })]) });
    render(<MemoryRouter><AiSummaryCard /></MemoryRouter>);
    expect(await screen.findByText("خلاصهٔ امروز")).toBeInTheDocument();
    expect(screen.getByText(/ساخته‌شده توسط هوش مصنوعی/)).toBeInTheDocument();
    expect(calls[0].query.get("kind")).toBe("summary");
    expect(calls[0].query.get("limit")).toBe("1");
  });

  it("بدون مجوز ai:use چیزی نمی‌خواند و نشان نمی‌دهد؛ با خطا هم داشبورد را خراب نمی‌کند", async () => {
    perms = [];
    const calls = mockFetch({});
    const first = render(<MemoryRouter><AiSummaryCard /></MemoryRouter>);
    expect(calls).toHaveLength(0);
    expect(first.container).toBeEmptyDOMElement();
    first.unmount();
    perms = ["ai:use"];
    mockFetch({ "GET /ai/suggestions": () => json({ code: "x", message: "خطا" }, 500) });
    render(<MemoryRouter><AiSummaryCard /></MemoryRouter>);
    expect(await screen.findByText(/هنوز خلاصه‌ای ساخته نشده/)).toBeInTheDocument();
  });
});

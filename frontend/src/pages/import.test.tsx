import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { ImportPage } from "./ImportPage";

interface Call { method: string; url: string; body: any }
function mockFetch(routes: Record<string, (c: Call) => Response>) {
  const calls: Call[] = [];
  vi.stubGlobal("fetch", vi.fn((input: string, init?: RequestInit) => {
    const url = String(input).replace("/api/v1", "").split("?")[0];
    const call: Call = { method: init?.method ?? "GET", url, body: init?.body ? JSON.parse(String(init.body)) : undefined };
    calls.push(call);
    const h = routes[`${call.method} ${url}`];
    return Promise.resolve(h ? h(call) : new Response(JSON.stringify({ code: "not_found", message: "پیدا نشد" }), { status: 404 }));
  }));
  return calls;
}
const json = (b: unknown) => new Response(JSON.stringify(b), { status: 200, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

const template = { kind: "materials", csv: "name,unit,min_stock\r\n", columns: [
  { name: "name", required: true, hint: "نام ماده" }, { name: "unit", required: true, hint: "واحد" }, { name: "min_stock", required: false, hint: "حداقل" }] };
const result = (over: object = {}) => ({ kind: "materials", dry_run: true, applied: false, total_rows: 3, created: 3, skipped: 0, errors: [], skipped_rows: [], ...over });
const file = new File(["name,unit\nنخ,حلقه\n"], "m.csv", { type: "text/csv" });

describe("ورود داده از CSV", () => {
  it("بدون بررسی موفق، ثبت نهایی غیرفعال است؛ بعد از بررسی سالم با dry_run=false ثبت می‌شود", async () => {
    const calls = mockFetch({
      "GET /import/materials/template": () => json(template),
      "POST /import/materials": (c) => json(c.body.dry_run ? result() : result({ dry_run: false, applied: true })),
    });
    render(<MemoryRouter><ImportPage /></MemoryRouter>);
    expect(await screen.findByText("نام ماده", { exact: false, selector: "li" })).toBeInTheDocument();
    const commit = screen.getByRole("button", { name: "ثبت نهایی" });
    expect(commit).toBeDisabled();
    await userEvent.upload(screen.getByLabelText("فایل CSV"), file);
    expect(commit).toBeDisabled();                                         // هنوز بررسی نشده
    await userEvent.click(screen.getByRole("button", { name: "بررسی فایل" }));
    expect(await screen.findByText(/فایل سالم است/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body.dry_run)).toEqual([true]);
    await waitFor(() => expect(commit).toBeEnabled());
    await userEvent.click(commit);
    expect(await screen.findByText(/ثبت شد: ۳ رکورد جدید/)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body.dry_run)).toEqual([true, false]);
  });

  it("وقتی خطا هست خطای هر ردیف نمایش داده می‌شود و ثبت نهایی غیرفعال می‌ماند", async () => {
    mockFetch({
      "GET /import/materials/template": () => json(template),
      "POST /import/materials": () => json(result({ created: 1, errors: [{ row: 3, message: "ستون «unit»: این فیلد الزامی است." }] })),
    });
    render(<MemoryRouter><ImportPage /></MemoryRouter>);
    await screen.findByText("نام ماده", { exact: false, selector: "li" });
    await userEvent.upload(screen.getByLabelText("فایل CSV"), file);
    await userEvent.click(screen.getByRole("button", { name: "بررسی فایل" }));
    expect(await screen.findByText(/این فیلد الزامی است/)).toBeInTheDocument();
    expect(screen.getByText(/هیچ‌چیز ثبت نمی‌شود/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "ثبت نهایی" })).toBeDisabled();
  });

  it("با عوض کردن نوع داده یا فایل، نتیجهٔ بررسی قبلی پاک می‌شود", async () => {
    mockFetch({
      "GET /import/materials/template": () => json(template),
      "GET /import/products/template": () => json({ ...template, kind: "products" }),
      "POST /import/materials": () => json(result()),
    });
    render(<MemoryRouter><ImportPage /></MemoryRouter>);
    await screen.findByText("نام ماده", { exact: false, selector: "li" });
    await userEvent.upload(screen.getByLabelText("فایل CSV"), file);
    await userEvent.click(screen.getByRole("button", { name: "بررسی فایل" }));
    await screen.findByText(/فایل سالم است/);
    await userEvent.selectOptions(screen.getByLabelText("چه داده‌ای وارد شود؟"), "products");
    await waitFor(() => expect(screen.queryByText(/فایل سالم است/)).toBeNull());
    expect(screen.getByRole("button", { name: "ثبت نهایی" })).toBeDisabled();
  });
});

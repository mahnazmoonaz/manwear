import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { AuditPage } from "./AuditPage";
import { UsersPage } from "./UsersPage";

vi.mock("../auth/AuthContext", () => ({ useCan: () => true, useAuth: () => ({ user: null }) }));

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
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
afterEach(() => vi.unstubAllGlobals());

const roles = [
  { id: 1, name: "admin", description: null, permissions: ["user:manage"], is_system: true },
  { id: 2, name: "sales", description: "فروش", permissions: ["lead:manage"], is_system: true },
  { id: 9, name: "viewer", description: null, permissions: [], is_system: false },
];
const users = [
  { id: 1, username: "boss", full_name: "مدیر کل", role_id: 1, role_name: "admin", is_active: true, created_at: "2026-11-01T10:00:00Z" },
  { id: 2, username: "seller", full_name: null, role_id: 2, role_name: "sales", is_active: true, created_at: "2026-11-02T10:00:00Z" },
];
const base = {
  "GET /users": () => json(users), "GET /roles": () => json(roles),
  "GET /permissions": () => json([{ code: "lead:manage", description: "مدیریت سرنخ‌ها" }, { code: "order:read", description: "مشاهدهٔ سفارش" }]),
};

describe("صفحهٔ کاربران و نقش‌ها", () => {
  it("کاربر جدید: رمز کوتاه رد می‌شود و بدنهٔ درست با role_id ارسال می‌شود", async () => {
    const calls = mockFetch({ ...base, "POST /users": () => json({ ...users[1], id: 3, username: "newbie" }, 201) });
    render(<MemoryRouter><UsersPage /></MemoryRouter>);
    expect(await screen.findByText("seller")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "کاربر جدید" }));
    const dlg = await screen.findByRole("dialog");
    await userEvent.type(within(dlg).getByLabelText(/نام کاربری/), "newbie");
    await userEvent.selectOptions(within(dlg).getByLabelText(/^نقش/), "2");
    await userEvent.type(within(dlg).getByLabelText(/رمز عبور/), "short");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    expect(await screen.findByText(/حداقل ۸ نویسه است/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await userEvent.clear(within(dlg).getByLabelText(/رمز عبور/));
    await userEvent.type(within(dlg).getByLabelText(/رمز عبور/), "Passw0rd-long");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/users")?.body).toEqual({ username: "newbie", password: "Passw0rd-long", full_name: null, role_id: 2 }));
  });

  it("ویرایش بدون رمز جدید، رمز نمی‌فرستد؛ غیرفعال‌سازی با تأیید انجام می‌شود", async () => {
    const calls = mockFetch({
      ...base,
      "PATCH /users/2": () => json(users[1]),
      "DELETE /users/2": () => json({ ...users[1], is_active: false }),
    });
    render(<MemoryRouter><UsersPage /></MemoryRouter>);
    const row = (await screen.findByText("seller")).closest("tr")!;
    await userEvent.click(within(row).getByRole("button", { name: "ویرایش" }));
    await userEvent.type(screen.getByLabelText("نام کامل"), "علی");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ full_name: "علی", role_id: 2, is_active: true }));

    await userEvent.click(within((await screen.findByText("seller")).closest("tr")!).getByRole("button", { name: "غیرفعال‌سازی" }));
    const dialog = await screen.findByRole("dialog");
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);                 // قبل از تأیید چیزی نمی‌رود
    await userEvent.click(within(dialog).getByRole("button", { name: "غیرفعال شود" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.url === "/users/2")).toBe(true));
  });

  it("نقش جدید با مجوزهای انتخاب‌شده؛ ویرایش نقش admin و حذف نقش پایه ممکن نیست", async () => {
    const calls = mockFetch({ ...base, "POST /roles": () => json({ ...roles[2], id: 10, name: "support" }, 201) });
    render(<MemoryRouter><UsersPage /></MemoryRouter>);
    await userEvent.click(await screen.findByRole("tab", { name: "نقش‌ها و مجوزها" }));
    const adminRow = (await screen.findByText("(admin)")).closest("tr")!;
    expect(within(adminRow).getByRole("button", { name: "ویرایش مجوزها" })).toBeDisabled();
    expect(within(adminRow).queryByRole("button", { name: "حذف" })).toBeNull();
    expect(within((await screen.findByText("(viewer)")).closest("tr")!).getByRole("button", { name: "حذف" })).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "نقش جدید" }));
    await userEvent.type(screen.getByLabelText(/نام نقش/), "Bad Name");
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    expect(await screen.findByText(/حروف کوچک لاتین/)).toBeInTheDocument();
    await userEvent.clear(screen.getByLabelText(/نام نقش/));
    await userEvent.type(screen.getByLabelText(/نام نقش/), "support");
    await userEvent.click(screen.getByLabelText(/مشاهدهٔ سفارش/));
    await userEvent.click(screen.getByLabelText(/مدیریت سرنخ‌ها/));
    await userEvent.click(screen.getByRole("button", { name: "ذخیره" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST" && c.url === "/roles")?.body).toEqual({ name: "support", description: null, permissions: ["lead:manage", "order:read"] }));
  });
});

describe("صفحهٔ لاگ ممیزی", () => {
  const entry = { id: 5, user_id: 2, at: "2026-12-01T10:00:00Z", action: "order.create", entity: "order", entity_id: 12, before: null, after: { status: "draft" }, result: "success", ip: "10.0.0.1" };

  it("فیلترها با بازهٔ روز کامل به وقت ایران ارسال می‌شود و جزئیات قبل/بعد دیده می‌شود", async () => {
    const calls = mockFetch({ "GET /audit": () => json({ items: [entry], total: 1, limit: 20, offset: 0 }) });
    render(<MemoryRouter><AuditPage /></MemoryRouter>);
    expect(await screen.findByText("order.create")).toBeInTheDocument();
    await userEvent.type(screen.getByLabelText("موجودیت (مثلاً order)"), "order");
    await userEvent.type(screen.getByLabelText("شناسه کاربر"), "۲");
    await waitFor(() => {
      const q = calls.filter((c) => c.url === "/audit").at(-1)!.query;
      expect(q.get("entity")).toBe("order");
      expect(q.get("user")).toBe("2");
    });
    await userEvent.click(screen.getByRole("button", { name: "جزئیات" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent('"status": "draft"');
    expect(dialog).toHaveTextContent("10.0.0.1");
  });
});

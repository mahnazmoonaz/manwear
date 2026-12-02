import { api, ApiError } from "./client";
import { tokens } from "./tokens";

const json = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

afterEach(() => {
  vi.restoreAllMocks();
  tokens.clear();
});

describe("کلاینت API", () => {
  it("پیام فارسی سرور را برمی‌گرداند", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json(409, { code: "bad_transition", message: "انتقال مجاز نیست" })));
    await expect(api("/orders/1/approve", { method: "POST" })).rejects.toMatchObject({ code: "bad_transition", message: "انتقال مجاز نیست" });
  });
  it("برای 403 پیام پیش‌فرض فارسی می‌دهد", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json(403, {})));
    await expect(api("/audit")).rejects.toMatchObject({ status: 403, message: "شما اجازهٔ انجام این کار را ندارید." });
  });
  it("خطای شبکه فارسی است", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("x"))));
    const e = (await api("/x").catch((err: unknown) => err)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.code).toBe("network_error");
  });
  it("خطای اعتبارسنجی 422 به فیلدها نگاشت می‌شود", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json(422, { detail: [{ loc: ["body", "qty"], msg: "نامعتبر" }] })));
    const e = (await api("/x", { method: "POST", body: {} }).catch((err: unknown) => err)) as ApiError;
    expect(e.fieldErrors.qty).toBe("نامعتبر");
  });
  it("خطای اعتبارسنجی بک‌اند (details) به فیلدها نگاشت می‌شود", async () => {
    vi.stubGlobal("fetch", vi.fn(() => json(422, { code: "validation_error", message: "داده‌های ورودی نامعتبر است.", details: [{ field: "min_stock", message: "کمتر از حد مجاز" }] })));
    const e = (await api("/x", { method: "POST", body: {} }).catch((err: unknown) => err)) as ApiError;
    expect(e.fieldErrors.min_stock).toBe("کمتر از حد مجاز");
    expect(e.message).toBe("داده‌های ورودی نامعتبر است.");
  });
  it("با 401 یک‌بار نوسازی و تکرار می‌کند", async () => {
    tokens.set("old", "r1");
    const f = vi.fn()
      .mockImplementationOnce(() => json(401, {}))
      .mockImplementationOnce(() => json(200, { access_token: "new", refresh_token: "r2" }))
      .mockImplementationOnce(() => json(200, { ok: true }));
    vi.stubGlobal("fetch", f);
    await expect(api("/auth/me")).resolves.toEqual({ ok: true });
    expect(tokens.getAccess()).toBe("new");
    expect(f).toHaveBeenCalledTimes(3);
  });
});

import { menuForRole } from "./menu";
import { normalizeUser } from "./AuthContext";

describe("نگاشت پاسخ /auth/me", () => {
  const raw = { id: 1, username: "moonaz", full_name: "مدیر سیستم", role_id: 1, role_name: "admin", permissions: ["ai:use", "audit:read"] };
  it("role_name به role نگاشت می‌شود و منوی admin کامل است", () => {
    const u = normalizeUser(raw);
    expect(u.role).toBe("admin");
    expect(u.permissions).toContain("audit:read");
    expect(menuForRole(u.role)).toHaveLength(15);
  });
  it("اگر role آمد هم کار می‌کند", () => {
    expect(normalizeUser({ id: 2, username: "a", role: "sales" }).role).toBe("sales");
  });
});

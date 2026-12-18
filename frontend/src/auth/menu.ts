import type { Role } from "../i18n/fa";

export interface MenuItem {
  path: string;
  label: string;
  roles: Role[];
}

// فقط برای نمایش منو. مجوز واقعی همیشه در سرور بررسی می‌شود.
export const MENU: MenuItem[] = [
  { path: "/dashboard", label: "داشبورد", roles: ["admin", "manager"] },
  { path: "/management", label: "داشبورد گرافیکی (نمایشی)", roles: ["admin", "manager"] },
  { path: "/customers", label: "مشتریان", roles: ["admin", "manager", "sales", "accountant"] },
  { path: "/suppliers", label: "تأمین‌کنندگان", roles: ["admin", "manager", "warehouse", "accountant"] },
  { path: "/orders", label: "سفارش‌ها", roles: ["admin", "manager", "sales", "warehouse", "production", "quality", "accountant"] },
  { path: "/products", label: "محصولات و BOM", roles: ["admin", "manager", "sales", "production"] },
  { path: "/materials", label: "مواد اولیه", roles: ["admin", "manager", "warehouse"] },
  { path: "/inventory", label: "انبار", roles: ["admin", "manager", "warehouse"] },
  { path: "/purchasing", label: "خرید", roles: ["admin", "manager", "warehouse"] },
  { path: "/production", label: "تولید", roles: ["admin", "manager", "production", "quality"] },
  { path: "/finance", label: "مالی", roles: ["admin", "manager", "accountant"] },
  { path: "/marketing", label: "بازاریابی", roles: ["admin", "manager", "sales"] },
  { path: "/assistant", label: "دستیار هوشمند", roles: ["admin", "manager"] },
  { path: "/reports", label: "گزارش‌ها", roles: ["admin", "manager", "sales"] },
  { path: "/users", label: "کاربران و نقش‌ها", roles: ["admin"] },
  { path: "/audit", label: "لاگ ممیزی", roles: ["admin", "manager"] },
];

export function menuForRole(role: Role | undefined): MenuItem[] {
  return role ? MENU.filter((m) => m.roles.includes(role)) : [];
}

export type Theme = "light" | "dark";
const KEY = "manwear.theme";

export function getStoredTheme(): Theme | null {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : null;
  } catch {
    return null;
  }
}
export function systemTheme(): Theme {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}
export function applyTheme(t: Theme): void {
  document.documentElement.dataset.theme = t;
}
export function saveTheme(t: Theme): void {
  try {
    localStorage.setItem(KEY, t);
  } catch {
    /* ذخیره‌سازی در دسترس نیست؛ فقط برای همین نشست اعمال می‌شود */
  }
}
export function initTheme(): void {
  applyTheme(getStoredTheme() ?? systemTheme());
}

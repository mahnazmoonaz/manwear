import "@testing-library/jest-dom/vitest";

/**
 * در بعضی نسخه‌های Node (مثلاً ۲۵) یک `localStorage` سراسریِ ناقص وجود دارد که جلوی نسخهٔ jsdom را می‌گیرد
 * و `localStorage.setItem/removeItem` خطا می‌دهد. اگر ناقص بود، یک جایگزین درون‌حافظه‌ای می‌گذاریم.
 */
function ensureLocalStorage(): void {
  let ok = false;
  try {
    ok = typeof localStorage !== "undefined" && typeof localStorage.removeItem === "function" && typeof localStorage.setItem === "function";
  } catch {
    ok = false;
  }
  if (ok) return;
  const data = new Map<string, string>();
  const storage: Storage = {
    get length() { return data.size; },
    clear: () => data.clear(),
    getItem: (k) => (data.has(k) ? data.get(k)! : null),
    key: (i) => [...data.keys()][i] ?? null,
    removeItem: (k) => { data.delete(k); },
    setItem: (k, v) => { data.set(k, String(v)); },
  };
  for (const target of [globalThis, window]) {
    Object.defineProperty(target, "localStorage", { value: storage, configurable: true, writable: true });
  }
}
ensureLocalStorage();

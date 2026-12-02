// توکن دسترسی فقط در حافظه؛ توکن نوسازی در localStorage (برای ماندن بعد از بازکردن دوباره صفحه).
const REFRESH_KEY = "manwear.refresh";
let accessToken: string | null = null;

export const tokens = {
  getAccess: () => accessToken,
  getRefresh: () => localStorage.getItem(REFRESH_KEY),
  set(access: string, refresh?: string) {
    accessToken = access;
    if (refresh) localStorage.setItem(REFRESH_KEY, refresh);
  },
  clear() {
    accessToken = null;
    localStorage.removeItem(REFRESH_KEY);
  },
};

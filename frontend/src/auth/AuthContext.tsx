import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, refreshSession, setUnauthorizedHandler } from "../api/client";
import { tokens } from "../api/tokens";
import type { Role } from "../i18n/fa";

export interface User {
  id: number;
  username: string;
  full_name?: string | null;
  role: Role;
  permissions: string[];
}

/** پاسخ واقعی /auth/me: نقش در فیلد role_name می‌آید (در صورت نبودن، role) */
export function normalizeUser(raw: any): User {
  return {
    id: raw.id,
    username: raw.username,
    full_name: raw.full_name ?? null,
    role: (raw.role_name ?? raw.role) as Role,
    permissions: Array.isArray(raw.permissions) ? raw.permissions : [],
  };
}

interface AuthState {
  user: User | null;
  loading: boolean;
  login: (username: string, password: string) => Promise<void>;
  logout: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);

  const logout = useCallback(() => {
    tokens.clear();
    setUser(null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(logout);
    return () => setUnauthorizedHandler(null);
  }, [logout]);

  // بازیابی نشست: با توکن نوسازی ذخیره‌شده، توکن دسترسی جدید بگیر و کاربر را بخوان.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        if (tokens.getRefresh() && (await refreshSession())) {
          const me = await api<unknown>("/auth/me");
          if (!cancelled) setUser(normalizeUser(me));
        }
      } catch {
        tokens.clear();
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const data = await api<{ access_token: string; refresh_token: string }>("/auth/login", {
      method: "POST",
      body: { username, password },
      skipAuth: true,
    });
    tokens.set(data.access_token, data.refresh_token);
    setUser(normalizeUser(await api<unknown>("/auth/me")));
  }, []);

  const value = useMemo(() => ({ user, loading, login, logout }), [user, loading, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth باید داخل AuthProvider استفاده شود");
  return ctx;
}

/** فقط برای نمایش/پنهان‌کردن دکمه‌ها؛ مجوز واقعی در سرور بررسی می‌شود. */
export function useCan(code: string): boolean {
  const { user } = useAuth();
  return !!user?.permissions.includes(code);
}

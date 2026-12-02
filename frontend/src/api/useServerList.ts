import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "./client";
import type { Page } from "./types";

export type ActiveFilter = "" | "true" | "false";

/** فهرست صفحه‌بندی‌شده با جستجو و فیلتر فعال/غیرفعال از API */
export function useServerList<T>(path: string, pageSize = 10, extra: Record<string, string> = {}) {
  const [page, setPage] = useState(1);
  const [q, setQuery] = useState("");
  const [active, setActiveState] = useState<ActiveFilter>("");
  const [data, setData] = useState<Page<T> | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const extraKey = JSON.stringify(extra);

  useEffect(() => {
    let stale = false;
    setLoading(true);
    api<Page<T>>(path, {
      query: { ...JSON.parse(extraKey), q, is_active: active, limit: pageSize, offset: (page - 1) * pageSize },
    })
      .then((d) => {
        if (stale) return;
        setData(d);
        setError(null);
      })
      .catch((e) => !stale && setError(errorMessage(e)))
      .finally(() => !stale && setLoading(false));
    return () => {
      stale = true;
    };
  }, [path, q, active, page, pageSize, tick, extraKey]);

  const setQ = useCallback((value: string) => {
    setQuery((prev) => {
      if (prev !== value) setPage(1);
      return value;
    });
  }, []);
  const setActive = useCallback((value: ActiveFilter) => {
    setActiveState(value);
    setPage(1);
  }, []);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  // با تغییر فیلتر اضافه، به صفحهٔ اول برگرد
  useEffect(() => setPage(1), [extraKey]);

  return { rows: data?.items ?? [], total: data?.total ?? 0, page, setPage, setQ, active, setActive, loading, error, reload, pageSize };
}

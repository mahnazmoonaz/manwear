import { useEffect, useMemo, useState, type ReactNode } from "react";
import { toEnDigits, toFaDigits } from "../lib/format";
import { Icon } from "./Icon";

export interface Column<T> {
  key: string;
  header: string;
  render?: (row: T) => ReactNode;
  /** مقدار قابل‌مرتب‌سازی؛ اگر نباشد ستون مرتب نمی‌شود */
  sortValue?: (row: T) => string | number;
}

interface Props<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  pageSize?: number;
  /** اگر داده شود، کادر جستجو نمایش داده می‌شود */
  searchText?: (row: T) => string;
  searchPlaceholder?: string;
  toolbar?: ReactNode;
  emptyText?: string;
}

const norm = (s: string) => toEnDigits(s).toLowerCase().replace(/ي/g, "ی").replace(/ك/g, "ک").trim();

export function DataTable<T>({ columns, rows, rowKey, pageSize = 8, searchText, searchPlaceholder = "جستجو…", toolbar, emptyText = "موردی برای نمایش نیست." }: Props<T>) {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [sort, setSort] = useState<{ key: string; dir: 1 | -1 } | null>(null);

  const processed = useMemo(() => {
    let out = rows;
    if (searchText && q.trim()) {
      const needle = norm(q);
      out = out.filter((r) => norm(searchText(r)).includes(needle));
    }
    const col = sort ? columns.find((c) => c.key === sort.key) : undefined;
    if (sort && col?.sortValue) {
      const get = col.sortValue;
      out = [...out].sort((a, b) => {
        const va = get(a);
        const vb = get(b);
        const cmp = typeof va === "number" && typeof vb === "number" ? va - vb : String(va).localeCompare(String(vb), "fa");
        return cmp * sort.dir;
      });
    }
    return out;
  }, [rows, columns, q, sort, searchText]);

  const pages = Math.max(1, Math.ceil(processed.length / pageSize));
  useEffect(() => setPage(1), [q, rows]);
  const current = Math.min(page, pages);
  const visible = processed.slice((current - 1) * pageSize, current * pageSize);

  const toggleSort = (key: string) =>
    setSort((s) => (s?.key === key ? (s.dir === 1 ? { key, dir: -1 } : null) : { key, dir: 1 }));

  return (
    <div>
      {(searchText || toolbar) && (
        <div className="table-tools">
          {searchText && (
            <label className="search">
              <Icon name="search" size={16} />
              <input type="search" aria-label="جستجو" placeholder={searchPlaceholder} value={q} onChange={(e) => setQ(e.target.value)} />
            </label>
          )}
          {toolbar}
        </div>
      )}
      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr>
              {columns.map((c) => (
                <th key={c.key} scope="col" aria-sort={sort?.key === c.key ? (sort.dir === 1 ? "ascending" : "descending") : undefined}>
                  {c.sortValue ? (
                    <button type="button" className="th-btn" onClick={() => toggleSort(c.key)}>
                      {c.header}
                      <span className="sort-mark">{sort?.key === c.key ? (sort.dir === 1 ? "▲" : "▼") : "↕"}</span>
                    </button>
                  ) : (
                    c.header
                  )}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr key={rowKey(r)}>
                {columns.map((c) => (
                  <td key={c.key}>{c.render ? c.render(r) : String((r as Record<string, unknown>)[c.key] ?? "—")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {visible.length === 0 && <div className="table-empty">{emptyText}</div>}
      </div>
      {processed.length > pageSize && (
        <div className="pager">
          <span>{toFaDigits(processed.length)} مورد</span>
          <div className="btns">
            <button type="button" className="btn" onClick={() => setPage(current - 1)} disabled={current <= 1}>قبلی</button>
            <span aria-live="polite">صفحهٔ {toFaDigits(current)} از {toFaDigits(pages)}</span>
            <button type="button" className="btn" onClick={() => setPage(current + 1)} disabled={current >= pages}>بعدی</button>
          </div>
        </div>
      )}
    </div>
  );
}

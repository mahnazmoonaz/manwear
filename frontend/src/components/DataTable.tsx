import { useEffect, useMemo, useState, type ReactNode } from "react";
import { toEnDigits, toFaDigits } from "../i18n/digits";
import { Button } from "./Button";

export interface Column<T> {
  key: string;
  header: string;
  render?: (row: T) => ReactNode;
  /** مقدار متنی برای جستجوی سمت کلاینت؛ پیش‌فرض row[key] */
  searchText?: (row: T) => string;
}

/** حالت سرور: جستجو و صفحه‌بندی را API انجام می‌دهد */
export interface ServerPaging {
  total: number;
  page: number; // از ۱
  pageSize: number;
  onPageChange: (page: number) => void;
  onSearch: (q: string) => void;
}

interface Props<T> {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string | number;
  pageSize?: number;
  searchable?: boolean;
  searchPlaceholder?: string;
  emptyText?: string;
  loading?: boolean;
  server?: ServerPaging;
  toolbar?: ReactNode;
  onRowClick?: (row: T) => void;
}

const normalize = (s: string) => toEnDigits(s).toLowerCase().replace(/ي/g, "ی").replace(/ك/g, "ک").trim();

export function DataTable<T>({
  columns, rows, rowKey, pageSize = 10, searchable = true, searchPlaceholder = "جستجو…",
  emptyText = "موردی برای نمایش نیست.", loading, server, toolbar, onRowClick,
}: Props<T>) {
  const [q, setQ] = useState("");
  const [clientPage, setClientPage] = useState(1);

  // در حالت سرور، جستجو با تأخیر کوتاه به API می‌رود.
  useEffect(() => {
    if (!server) return;
    const t = setTimeout(() => server.onSearch(q), 300);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q]);

  useEffect(() => setClientPage(1), [q]);

  const filtered = useMemo(() => {
    if (server || !q.trim()) return rows;
    const needle = normalize(q);
    return rows.filter((r) =>
      columns.some((c) => {
        const text = c.searchText ? c.searchText(r) : String((r as Record<string, unknown>)[c.key] ?? "");
        return normalize(text).includes(needle);
      }),
    );
  }, [rows, columns, q, server]);

  const size = server?.pageSize ?? pageSize;
  const total = server ? server.total : filtered.length;
  const page = server ? server.page : clientPage;
  const pages = Math.max(1, Math.ceil(total / size));
  const visible = server ? rows : filtered.slice((page - 1) * size, page * size);
  const goto = (p: number) => (server ? server.onPageChange(p) : setClientPage(p));

  return (
    <div>
      {(searchable || toolbar) && (
        <div className="table-tools">
          {searchable && (
            <input
              className="input"
              type="search"
              aria-label="جستجو"
              placeholder={searchPlaceholder}
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          )}
          {toolbar}
        </div>
      )}
      <div className="table-wrap">
        <table className="data">
          <thead>
            <tr>{columns.map((c) => <th key={c.key} scope="col">{c.header}</th>)}</tr>
          </thead>
          <tbody>
            {visible.map((r) => (
              <tr key={rowKey(r)} onClick={onRowClick ? () => onRowClick(r) : undefined} style={onRowClick ? { cursor: "pointer" } : undefined}>
                {columns.map((c) => (
                  <td key={c.key}>{c.render ? c.render(r) : String((r as Record<string, unknown>)[c.key] ?? "—")}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
        {loading ? (
          <div className="table-empty" role="status">در حال بارگذاری…</div>
        ) : visible.length === 0 ? (
          <div className="table-empty">{emptyText}</div>
        ) : null}
      </div>
      <div className="pager">
        <span>{toFaDigits(total)} مورد</span>
        <div className="btns">
          <Button onClick={() => goto(page - 1)} disabled={page <= 1}>قبلی</Button>
          <span aria-live="polite">صفحهٔ {toFaDigits(page)} از {toFaDigits(pages)}</span>
          <Button onClick={() => goto(page + 1)} disabled={page >= pages}>بعدی</Button>
        </div>
      </div>
    </div>
  );
}

import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import type { AiSuggestion, Page } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime } from "../i18n/format";
import { AI_STATUS_LABELS } from "../i18n/ai";

/** کارت «خلاصهٔ هوشمند امروز» برای داشبورد. فقط برای کاربر دارای ai:use؛ خطا یا غیرفعال بودن، داشبورد را مختل نمی‌کند. */
export function AiSummaryCard() {
  const allowed = useCan("ai:use");
  const [latest, setLatest] = useState<AiSuggestion | null | undefined>(undefined);

  useEffect(() => {
    if (!allowed) return;
    api<Page<AiSuggestion>>("/ai/suggestions", { query: { kind: "summary", limit: 1 } })
      .then((p) => setLatest(p.items[0] ?? null))
      .catch(() => setLatest(null));
  }, [allowed]);

  if (!allowed || latest === undefined) return null;
  return (
    <section aria-labelledby="ai-sum-h" style={{ marginBottom: 24 }}>
      <h2 id="ai-sum-h">خلاصهٔ هوشمند</h2>
      <div className="card">
        {latest === null ? (
          <p>هنوز خلاصه‌ای ساخته نشده است. <Link className="link" to="/assistant">رفتن به دستیار</Link></p>
        ) : (
          <>
            <h3 style={{ marginTop: 0 }}>{latest.payload.title ?? "خلاصه"}</h3>
            <ul style={{ margin: 0, paddingInlineStart: 18 }}>
              {(latest.payload.reasons ?? []).map((r) => <li key={r}>{toFaDigits(r)}</li>)}
            </ul>
            <p className="muted">
              ساخته‌شده توسط هوش مصنوعی در {formatDateTime(latest.created_at)} — {AI_STATUS_LABELS[latest.status] ?? latest.status}. پیش از تصمیم، داده‌های پشتیبان را ببینید:{" "}
              <Link className="link" to="/assistant">جزئیات و داده‌های پشتیبان</Link>
            </p>
          </>
        )}
      </div>
    </section>
  );
}

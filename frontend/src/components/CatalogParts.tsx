import type { ActiveFilter } from "../api/useServerList";

export function ActiveBadge({ active }: { active: boolean }) {
  return <span className={`badge ${active ? "ok" : "off"}`}>{active ? "فعال" : "غیرفعال"}</span>;
}

export function ActiveFilterSelect({ value, onChange }: { value: ActiveFilter; onChange: (v: ActiveFilter) => void }) {
  return (
    <select className="input filter" aria-label="وضعیت" value={value} onChange={(e) => onChange(e.target.value as ActiveFilter)}>
      <option value="">همهٔ وضعیت‌ها</option>
      <option value="true">فقط فعال</option>
      <option value="false">فقط غیرفعال</option>
    </select>
  );
}

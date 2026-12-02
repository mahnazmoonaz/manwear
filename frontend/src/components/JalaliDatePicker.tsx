import { useEffect, useId, useRef, useState } from "react";
import { toFaDigits } from "../i18n/digits";
import {
  JALALI_MONTHS, JALALI_WEEKDAYS_SHORT, formatJalaliNumeric, isoToJalali, jalaliMonthLength, jalaliToIso,
  jalaliWeekday, todayJalali, type JalaliDate,
} from "../lib/jalali";
import { Button } from "./Button";
import { Field } from "./Form";

interface Props {
  label: string;
  /** تاریخ میلادی ISO («YYYY-MM-DD») یا رشتهٔ خالی */
  value: string;
  onChange: (iso: string) => void;
  error?: string;
  hint?: string;
  required?: boolean;
}

/** انتخاب تاریخ شمسی؛ مقدار ورودی/خروجی ISO میلادی است تا مستقیم به API برود. */
export function JalaliDatePicker({ label, value, onChange, error, hint, required }: Props) {
  const [open, setOpen] = useState(false);
  const selected = value ? isoToJalali(value) : null;
  const today = todayJalali();
  const [view, setView] = useState<{ jy: number; jm: number }>(() => ({
    jy: (selected ?? today).jy,
    jm: (selected ?? today).jm,
  }));
  const rootRef = useRef<HTMLDivElement>(null);
  const popId = useId();

  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const shift = (delta: number) =>
    setView(({ jy, jm }) => {
      const idx = jy * 12 + (jm - 1) + delta;
      return { jy: Math.floor(idx / 12), jm: (idx % 12) + 1 };
    });

  const pick = (jd: number) => {
    onChange(jalaliToIso({ jy: view.jy, jm: view.jm, jd }));
    setOpen(false);
  };

  const lead = jalaliWeekday({ jy: view.jy, jm: view.jm, jd: 1 });
  const days = jalaliMonthLength(view.jy, view.jm);
  const same = (a: JalaliDate | null, jd: number) => !!a && a.jy === view.jy && a.jm === view.jm && a.jd === jd;

  return (
    <Field label={label} error={error} hint={hint} required={required}>
      {({ id, describedBy, invalid }) => (
        <div className="dp" ref={rootRef}>
          <input
            id={id}
            className="input num"
            readOnly
            aria-invalid={invalid}
            aria-describedby={describedBy}
            aria-haspopup="dialog"
            aria-expanded={open}
            aria-controls={popId}
            placeholder="انتخاب تاریخ"
            value={selected ? toFaDigits(formatJalaliNumeric(selected)) : ""}
            onClick={() => setOpen((o) => !o)}
            onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setOpen((o) => !o))}
          />
          {open && (
            <div className="dp-pop" id={popId} role="dialog" aria-label="تقویم شمسی">
              <div className="dp-head">
                <Button variant="ghost" aria-label="ماه بعد" onClick={() => shift(1)}>›</Button>
                <span className="title">{JALALI_MONTHS[view.jm - 1]} {toFaDigits(view.jy)}</span>
                <Button variant="ghost" aria-label="ماه قبل" onClick={() => shift(-1)}>‹</Button>
              </div>
              <div className="dp-grid">
                {JALALI_WEEKDAYS_SHORT.map((w) => <div key={w} className="wd">{w}</div>)}
                {Array.from({ length: lead }, (_, i) => <span key={`b${i}`} />)}
                {Array.from({ length: days }, (_, i) => {
                  const d = i + 1;
                  const cls = ["dp-day", same(selected, d) ? "selected" : "", same(today, d) ? "today" : ""].join(" ").trim();
                  return (
                    <button key={d} type="button" className={cls} onClick={() => pick(d)} aria-pressed={same(selected, d)}>
                      {toFaDigits(d)}
                    </button>
                  );
                })}
              </div>
              <div className="dp-foot">
                <Button variant="ghost" onClick={() => (onChange(jalaliToIso(today)), setOpen(false))}>امروز</Button>
                {!required && value && <Button variant="ghost" onClick={() => (onChange(""), setOpen(false))}>پاک کردن</Button>}
              </div>
            </div>
          )}
        </div>
      )}
    </Field>
  );
}

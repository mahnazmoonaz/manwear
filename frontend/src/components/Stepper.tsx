export interface Step {
  key: string;
  label: string;
}

interface Props {
  steps: Step[];
  /** کلید مرحلهٔ فعلی */
  current: string;
  /** مرحله‌هایی که در مسیر فعلی رد می‌شوند (مثل انتظار خرید) کم‌رنگ نمایش داده شوند */
  skipped?: string[];
  /** وضعیت پایانی ناموفق (مثل لغو) برای نمایش با رنگ خطا */
  cancelled?: boolean;
  ariaLabel?: string;
}

/** نوار وضعیت: مرحله‌های قبل از فعلی «انجام‌شده»، فعلی «جاری» و بقیه «در انتظار» */
export function Stepper({ steps, current, skipped = [], cancelled, ariaLabel = "مراحل" }: Props) {
  const idx = steps.findIndex((s) => s.key === current);
  return (
    <ol className={`stepper ${cancelled ? "cancelled" : ""}`} aria-label={ariaLabel}>
      {steps.map((s, i) => {
        const state = i < idx ? "done" : i === idx ? "current" : "";
        const cls = [state, skipped.includes(s.key) ? "skipped" : ""].filter(Boolean).join(" ");
        return (
          <li key={s.key} className={cls} aria-current={state === "current" ? "step" : undefined}>
            {s.label}
          </li>
        );
      })}
    </ol>
  );
}

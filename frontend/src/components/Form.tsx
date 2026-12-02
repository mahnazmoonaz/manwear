import { useId, type FormEvent, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { toEnDigits } from "../i18n/digits";
import { Button } from "./Button";

interface FieldProps {
  label: string;
  error?: string;
  hint?: string;
  required?: boolean;
  children: (ids: { id: string; describedBy?: string; invalid: boolean }) => ReactNode;
}

/** برچسب + کنترل + راهنما + خطا، با ارتباط درست برای دسترس‌پذیری */
export function Field({ label, error, hint, required, children }: FieldProps) {
  const id = useId();
  const describedBy = error ? `${id}-err` : hint ? `${id}-hint` : undefined;
  return (
    <div className="field">
      <label htmlFor={id}>
        {label}
        {required && <span className="req" aria-hidden="true">*</span>}
      </label>
      {children({ id, describedBy, invalid: !!error })}
      {error ? (
        <div id={`${id}-err`} className="error" role="alert">{error}</div>
      ) : hint ? (
        <div id={`${id}-hint`} className="hint">{hint}</div>
      ) : null}
    </div>
  );
}

type BaseProps = { label: string; error?: string; hint?: string };

interface TextProps extends BaseProps, Omit<InputHTMLAttributes<HTMLInputElement>, "onChange" | "value"> {
  value: string;
  onChange: (value: string) => void;
  /** اگر true باشد ارقام فارسی هنگام تایپ به لاتین تبدیل می‌شوند (برای مقدار/قیمت/تعداد) */
  numeric?: boolean;
}

export function TextField({ label, error, hint, required, value, onChange, numeric, className = "", ...rest }: TextProps) {
  return (
    <Field label={label} error={error} hint={hint} required={required}>
      {({ id, describedBy, invalid }) => (
        <input
          id={id}
          className={`input ${numeric ? "num" : ""} ${className}`.trim()}
          aria-invalid={invalid}
          aria-describedby={describedBy}
          required={required}
          inputMode={numeric ? "decimal" : rest.inputMode}
          value={value}
          onChange={(e) => onChange(numeric ? toEnDigits(e.target.value) : e.target.value)}
          {...rest}
        />
      )}
    </Field>
  );
}

interface SelectProps extends BaseProps, Omit<SelectHTMLAttributes<HTMLSelectElement>, "onChange" | "value"> {
  value: string;
  onChange: (value: string) => void;
  options: { value: string; label: string }[];
  placeholder?: string;
}

export function SelectField({ label, error, hint, required, value, onChange, options, placeholder, ...rest }: SelectProps) {
  return (
    <Field label={label} error={error} hint={hint} required={required}>
      {({ id, describedBy, invalid }) => (
        <select
          id={id}
          className="input"
          aria-invalid={invalid}
          aria-describedby={describedBy}
          required={required}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          {...rest}
        >
          {placeholder !== undefined && <option value="">{placeholder}</option>}
          {options.map((o) => (
            <option key={o.value} value={o.value}>{o.label}</option>
          ))}
        </select>
      )}
    </Field>
  );
}

interface TextAreaProps extends BaseProps, Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "onChange" | "value"> {
  value: string;
  onChange: (value: string) => void;
}

export function TextAreaField({ label, error, hint, required, value, onChange, ...rest }: TextAreaProps) {
  return (
    <Field label={label} error={error} hint={hint} required={required}>
      {({ id, describedBy, invalid }) => (
        <textarea
          id={id}
          className="input"
          aria-invalid={invalid}
          aria-describedby={describedBy}
          required={required}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          {...rest}
        />
      )}
    </Field>
  );
}

interface FormProps {
  onSubmit: () => void | Promise<void>;
  submitLabel?: string;
  submitting?: boolean;
  /** خطای کلی فرم (مثلاً پیام فارسی سرور) */
  error?: string | null;
  onCancel?: () => void;
  children: ReactNode;
}

export function Form({ onSubmit, submitLabel = "ذخیره", submitting, error, onCancel, children }: FormProps) {
  const handle = (e: FormEvent) => {
    e.preventDefault();
    void onSubmit();
  };
  return (
    <form className="form" onSubmit={handle} noValidate>
      {error && <div className="form-error" role="alert">{error}</div>}
      {children}
      <div className="form-actions">
        <Button type="submit" variant="primary" disabled={submitting}>
          {submitting ? "در حال ثبت…" : submitLabel}
        </Button>
        {onCancel && <Button onClick={onCancel} disabled={submitting}>انصراف</Button>}
      </div>
    </form>
  );
}

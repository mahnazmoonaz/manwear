import { forwardRef, type ButtonHTMLAttributes } from "react";

type Variant = "default" | "primary" | "danger" | "ghost";

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant }>(
  function Button({ variant = "default", className = "", type = "button", ...rest }, ref) {
    const v = variant === "default" ? "" : variant;
    return <button ref={ref} type={type} className={`btn ${v} ${className}`.trim()} {...rest} />;
  },
);

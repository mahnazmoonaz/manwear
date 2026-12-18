import type { ReactNode } from "react";

export type Tone = "ok" | "warn" | "off" | "info" | "muted";

export function Badge({ tone = "muted", children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

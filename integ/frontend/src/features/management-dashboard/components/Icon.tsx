export type IconName =
  | "dashboard" | "orders" | "inventory" | "bell" | "menu" | "sun" | "moon" | "sales" | "cost" | "profit"
  | "check" | "close" | "search" | "up" | "down";

const PATHS: Record<IconName, string> = {
  dashboard: "M4 4h7v7H4zM13 4h7v4h-7zM13 11h7v9h-7zM4 14h7v6H4z",
  orders: "M9 4h6v3H9zM7 5H5v15h14V5h-2M8 12h8M8 16h5",
  inventory: "M3 8l9-5 9 5v8l-9 5-9-5zM3 8l9 5 9-5M12 13v8",
  bell: "M6 17v-6a6 6 0 0112 0v6l2 2H4zM10 21h4",
  menu: "M4 6h16M4 12h16M4 18h16",
  sun: "M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6L7 7M17 17l1.4 1.4M5.6 18.4L7 17M17 7l1.4-1.4M12 8a4 4 0 100 8 4 4 0 000-8z",
  moon: "M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z",
  sales: "M3 17l6-6 4 4 8-8M15 7h6v6",
  cost: "M3 7h18v12H3zM3 7l3-3h12l3 3M16 13h2",
  profit: "M12 3v18M16 7.5C16 6 14.5 5 12 5S8 6 8 8s2 3 4 3 4 1 4 3-1.5 3-4 3-4-1-4-2.5",
  check: "M5 12l5 5 9-10",
  close: "M6 6l12 12M18 6L6 18",
  search: "M11 4a7 7 0 100 14 7 7 0 000-14zM21 21l-5-5",
  up: "M12 19V5M5 12l7-7 7 7",
  down: "M12 5v14M19 12l-7 7-7-7",
};

export function Icon({ name, size = 20 }: { name: IconName; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}

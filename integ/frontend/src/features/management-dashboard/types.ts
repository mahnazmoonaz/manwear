export type Period = "daily" | "monthly" | "yearly";

export interface SeriesPoint {
  label: string;
  sales: number; // ریال
  costs: number; // ریال
  orders: number;
}

export type OrderStatus =
  | "pending_approval" | "approved" | "waiting_purchase" | "materials_allocated"
  | "in_production" | "qc" | "ready" | "delivered" | "closed" | "cancelled";

export interface OrderRow {
  id: number;
  customer: string;
  status: OrderStatus;
  dueDate: string; // شمسی، مثل ۱۴۰۵/۰۹/۲۰
  total: number; // ریال
  items: number;
}

export interface MaterialRow {
  id: number;
  name: string;
  unit: string;
  stock: number;
  reserved: number;
  min: number;
}

export type NotificationLevel = "danger" | "warning" | "info" | "success";

export interface AppNotification {
  id: number;
  level: NotificationLevel;
  title: string;
  body: string;
  time: string;
  read: boolean;
}

export type PageId = "dashboard" | "orders" | "inventory" | "notifications";

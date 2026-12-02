export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}
export interface Party {
  id: number;
  name: string;
  phone: string | null;
  address: string | null;
  is_active: boolean;
}
export interface Material {
  id: number;
  name: string;
  unit: string;
  min_stock: number;
  is_active: boolean;
}
export interface Product {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
}
export interface Variant {
  id: number;
  product_id: number;
  size: string;
  color: string;
  sku: string;
  is_active: boolean;
}
export interface BomItem {
  id: number;
  product_id: number;
  material_id: number;
  material_name: string;
  material_unit: string;
  material_is_active: boolean;
  qty_per_unit: number;
  waste_percent: number;
}

export interface OrderRow {
  id: number;
  customer_id: number;
  customer_name: string;
  status: string;
  due_date: string | null;
  total_price: number;
  items_count: number;
  created_at: string;
}
export interface OrderItem {
  id: number;
  variant_id: number;
  product_id: number;
  product_name: string;
  sku: string;
  size: string;
  color: string;
  qty: number;
  unit_price: number;
  line_total: number;
}
export interface OrderDetail {
  id: number;
  customer_id: number;
  customer_name: string;
  status: string;
  due_date: string | null;
  total_price: number;
  price_approved_by: number | null;
  price_approved_at: string | null;
  note: string | null;
  created_at: string;
  created_by: number | null;
  items: OrderItem[];
  /** عملیات مجاز برای کاربر فعلی در وضعیت فعلی (سرور تعیین می‌کند) */
  actions: ("edit" | "submit" | "approve" | "cancel")[];
  next_statuses: string[];
}

export interface Customer extends Party {}

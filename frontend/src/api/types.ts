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
  actions: ("edit" | "submit" | "approve" | "cancel" | "check_materials" | "allocate" | "request_purchase" | "start_production" | "deliver" | "record_payment" | "close")[];
  next_statuses: string[];
  // فیلدهای تحویل را سرور همیشه می‌فرستد؛ اختیاری‌اند تا داده‌های قدیمی/آزمایشی هم معتبر باشند
  delivered_at?: string | null;
  /** محصول آمادهٔ تحویل (فقط در وضعیت ready) */
  to_deliver?: DeliverLine[];
  /** مبلغ‌ها فقط در وضعیت delivered/closed پر است */
  delivered_amount?: number | null;
  received_amount?: number | null;
  balance?: number | null;
}
export interface DeliverLine {
  variant_id: number;
  product_name: string;
  sku: string;
  size: string;
  color: string;
  qty: number;
  ordered_qty: number;
  unit_price: number;
  amount: number;
}

export interface Customer extends Party {}

export interface StockRow {
  material_id: number;
  name: string;
  unit: string;
  min_stock: number;
  is_active: boolean;
  stock: number;
  reserved: number;
  available: number;
  below_min: boolean;
}
export interface MaterialMove {
  id: number;
  material_id: number;
  type: "receipt" | "issue" | "adjust" | "return";
  qty: number;
  balance_after: number;
  ref_type: string | null;
  ref_id: number | null;
  unit_cost: number | null;
  created_at: string;
  created_by_name: string | null;
}
export interface NeedLine {
  material_id: number;
  material_name: string;
  unit: string;
  required: number;
  issued: number;
  remaining: number;
  stock: number;
  reserved_by_others: number;
  available: number;
  shortfall: number;
}
export interface Needs {
  order_id: number;
  status: string;
  sufficient: boolean;
  has_reservation: boolean;
  lines: NeedLine[];
}

export interface PurchaseRequest {
  id: number;
  order_id: number | null;
  status: string;
  created_at: string;
  purchase_order_id: number | null;
  items: { material_id: number; material_name: string; unit: string; qty: number }[];
}
export interface PurchaseOrderRow {
  id: number;
  request_id: number | null;
  order_id: number | null;
  supplier_name: string;
  status: string;
  total_amount: number;
  items_count: number;
  received_items_count: number;
  created_at: string;
}
export interface PoItem {
  id: number;
  material_id: number;
  material_name: string;
  unit: string;
  qty: number;
  unit_price: number;
  received_qty: number;
  remaining_qty: number;
  line_total: number;
}
export interface PurchaseOrder {
  id: number;
  request_id: number | null;
  order_id: number | null;
  supplier_id: number;
  supplier_name: string;
  status: string;
  approved_by: number | null;
  approved_at: string | null;
  created_at: string;
  total_amount: number;
  received_amount: number;
  items: PoItem[];
  /** عملیات مجاز برای کاربر فعلی (سرور تعیین می‌کند) */
  actions: ("approve" | "receive")[];
}

export interface Stage {
  code: string;
  name: string;
  input: number;
  good: number;
  defective: number;
  scrap: number;
  wip: number;
  waste_rate: number | null;
}
export interface QcCheck {
  id: number;
  result: "pass" | "fail";
  reason: string | null;
  decision: "rework" | "accept" | "reject" | null;
  decided_by_name: string | null;
  created_at: string;
}
export interface RunLog {
  id: number;
  step_code: string;
  step_name: string;
  good: number;
  defective: number;
  scrap: number;
  operator_name: string | null;
  at: string;
}
export interface RunDetail {
  id: number;
  order_id: number;
  customer_name: string;
  order_status: string;
  status: string;
  created_at: string;
  ordered_qty: number;
  stages: Stage[];
  outstanding_defects: number;
  accepted_qty: number;
  rejected_qty: number;
  final_good: number;
  waste_rate: number | null;
  pending_decision: boolean;
  checks: QcCheck[];
  logs: RunLog[];
  /** عملیات مجاز برای کاربر فعلی (سرور تعیین می‌کند) */
  actions: ("log" | "qc" | "decide")[];
}
export interface RunRow {
  id: number;
  order_id: number;
  customer_name: string;
  status: string;
  ordered_qty: number;
  final_good: number;
  waste_rate: number | null;
  created_at: string;
}

export interface DashboardData {
  month: { from: string; to: string; label: string };
  cards: { open_orders: number; in_production: number; low_stock: number | null; month_sales: number | null; month_orders: number | null };
  alerts: { code: string; level: "danger" | "warning" | "info"; title: string; count: number; items: { label: string; path: string }[] }[];
}
export interface SalesReport {
  date_from: string;
  date_to: string;
  summary: { orders_count: number; delivered_qty: number; sales_amount: number; received_amount: number };
  rows: { order_id: number; customer_name: string; delivered_date: string; delivered_date_jalali: string; qty: number; amount: number }[];
  by_product: { product_name: string; qty: number; amount: number }[];
}
export interface ProductionReport {
  date_from: string;
  date_to: string;
  summary: { runs_started: number; completed_runs: number; finished_goods: number; qc_pass: number; qc_fail: number; processed: number; defective: number; scrap: number; waste_rate: number | null };
  rows: { code: string; name: string; good: number; defective: number; scrap: number; processed: number; waste_rate: number | null }[];
}
export interface InventoryReport {
  date_from: string;
  date_to: string;
  summary: { materials_count: number; below_min_count: number; receipts_value: number };
  rows: { material_id: number; name: string; unit: string; opening: number; receipts: number; issues: number; returns: number; adjustments: number; closing: number; min_stock: number; below_min: boolean; receipts_value: number }[];
}

export type FinType = "income" | "expense" | "receipt" | "payment";
export interface FinEntry {
  id: number;
  type: FinType;
  amount: number;
  entry_date: string;
  entry_date_jalali: string;
  description: string | null;
  status: "draft" | "approved" | "void";
  customer_id: number | null;
  customer_name: string | null;
  supplier_id: number | null;
  supplier_name: string | null;
  order_id: number | null;
  approved_by: number | null;
  approved_by_name: string | null;
  reversal_of_id: number | null;
  replaces_id: number | null;
  is_effective: boolean;
  created_at: string;
  /** عملیات مجاز برای کاربر فعلی (سرور تعیین می‌کند) */
  actions: ("edit" | "approve" | "void" | "amend")[];
}
export interface FinAccountRow {
  party_id: number;
  name: string;
  is_active: boolean;
  debit: number;
  credit: number;
  balance: number;
  state: "debtor" | "creditor" | "settled";
}
export interface Statement {
  party: { id: number; name: string; kind: "customer" | "supplier" };
  debit: number;
  credit: number;
  balance: number;
  state: "debtor" | "creditor" | "settled";
  items: { id: number; type: FinType; amount: number; signed_effect: number; entry_date: string; entry_date_jalali: string; description: string | null; status: string; order_id: number | null; reversal_of_id: number | null; running_balance: number }[];
  total: number;
  limit: number;
  offset: number;
}

export interface CostParams {
  labor_rates: { step_code: string; step_name: string; amount: number | null }[];
  overhead: { percent: number; base: "labor" | "materials" } | null;
}
export interface CostReport {
  order_id: number;
  frozen: boolean;
  frozen_at: string | null;
  provisional: boolean;
  materials: { material_id: number; name: string; unit: string; qty: number; avg_cost: number | null; amount: number }[];
  labor: { step_code: string; name: string; rate: number | null; qty: number; amount: number }[];
  overhead: { percent: number | null; base: "labor" | "materials" | null; amount: number };
  materials_cost: number;
  labor_cost: number;
  overhead_cost: number;
  total_cost: number;
  qty: number;
  unit_cost: number | null;
  warnings: { code: string; message: string }[];
}
export interface CostRow {
  order_id: number;
  customer_name: string;
  delivered_at: string | null;
  delivered_qty: number;
  materials_cost: number;
  labor_cost: number;
  overhead_cost: number;
  total_cost: number;
  unit_cost: number | null;
  has_warnings: boolean;
}

// ---------- بازاریابی ----------
export interface Lead { id: number; contact: string; source: string | null; status: string; created_at: string }
export interface QuoteRow { id: number; lead_id: number | null; customer_id: number | null; party_name: string; total: number; status: string; created_at: string }
export interface QuoteItemOut { id: number; variant_id: number; product_name: string; sku: string; size: string; color: string; qty: number; unit_price: number; line_total: number }
export interface QuoteDetail extends QuoteRow { items: QuoteItemOut[]; actions: string[] }
export interface Campaign { id: number; content: string; status: string; approved_by: number | null; created_at: string }
export interface SalesAnalysis {
  date_from: string;
  date_to: string;
  top_products: { product_name: string; qty: number; amount: number }[];
  repeat_customers: { customer_id: number; customer_name: string; orders_count: number; amount: number }[];
  leads_total: number;
  leads_by_status: { key: string; count: number }[];
  leads_by_source: { key: string; count: number }[];
  lead_conversion_rate: number | null;
}

// ---------- کاربران، نقش‌ها، ممیزی ----------
export interface UserRow { id: number; username: string; full_name: string | null; role_id: number; role_name: string; is_active: boolean; created_at: string }
export interface RoleRow { id: number; name: string; description: string | null; permissions: string[]; is_system: boolean }
export interface PermissionRow { code: string; description: string | null }
export interface AuditEntry {
  id: number; user_id: number | null; at: string; action: string; entity: string; entity_id: number | null;
  before: Record<string, unknown> | null; after: Record<string, unknown> | null; result: string; ip: string | null;
}

// ---------- ورود CSV ----------
export interface ImportRowMessage { row: number; message: string }
export interface ImportResult {
  kind: string; dry_run: boolean; applied: boolean; total_rows: number; created: number; skipped: number;
  errors: ImportRowMessage[]; skipped_rows: ImportRowMessage[];
}
export interface ImportTemplate { kind: string; csv: string; columns: { name: string; required: boolean; hint: string }[] }

// ---------- دستیار هوشمند ----------
export interface AiStatus { enabled: boolean; model: string | null }
export interface AiSource { tool: string; as_of: string; records: { entity: string; id: number }[] }
export interface AiAnswer { answer: string; answer_withheld: boolean; ungrounded_numbers: string[]; sources: AiSource[]; tools_used: string[] }
export interface AiEvidence { entity: string; id: number; metric: string; value: number | string }
export interface AiSuggestion {
  id: number; kind: string; status: string; model: string | null; created_at: string; decided_by: number | null; decided_at: string | null;
  payload: { title?: string; message?: string; reasons?: string[]; confidence?: number; proposed_action?: { type: string; params: Record<string, unknown> } };
  evidence: AiEvidence[] | Record<string, unknown> | null;
}

export interface AnalysisItem { name: string; label: string; status: "ok" | "insufficient_data" | "error"; created: number; reason: string | null }
export interface AnalyzeResult { created: number; analyses: AnalysisItem[] }

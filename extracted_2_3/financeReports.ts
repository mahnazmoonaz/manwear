export interface PartyAmount {
  party_id: number | null;
  name: string;
  amount: number;
}
export interface FinanceSummary {
  sales: number;
  expenses: number;
  profit: number;
  cash_in: number;
  cash_out: number;
  net_cash: number;
  receivables: number;
  payables: number;
  draft_count: number;
  draft_amount: number;
}
export interface FinanceReport {
  date_from: string;
  date_to: string;
  as_of: string;
  basis: string;
  summary: FinanceSummary;
  sales_by_customer: PartyAmount[];
  expenses_by_supplier: PartyAmount[];
  receivable_accounts: PartyAmount[];
  payable_accounts: PartyAmount[];
}
export interface Period {
  id: number;
  start_date: string;
  end_date: string;
  start_jalali: string;
  end_jalali: string;
  status: "open" | "closed";
  created_at: string;
  /** عملیات مجاز برای کاربر فعلی (سرور تعیین می‌کند) */
  actions: "close"[];
}
export interface ClosePreview {
  period: Period;
  summary: FinanceSummary;
  effective_count: number;
  draft_count: number;
  draft_amount: number;
  can_close: boolean;
  blockers: { code: string; message: string }[];
}

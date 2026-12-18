import type { OrderRow } from "../types";
import { ORDER_STATUS_LABELS, ORDER_STATUS_TONE } from "../lib/labels";
import { formatRial, toFaDigits } from "../lib/format";
import { Badge } from "./Badge";
import { DataTable, type Column } from "./DataTable";
import type { ReactNode } from "react";

const COLUMNS: Column<OrderRow>[] = [
  { key: "id", header: "شماره", render: (r) => toFaDigits(r.id), sortValue: (r) => r.id },
  { key: "customer", header: "مشتری", sortValue: (r) => r.customer },
  { key: "status", header: "وضعیت", render: (r) => <Badge tone={ORDER_STATUS_TONE[r.status]}>{ORDER_STATUS_LABELS[r.status]}</Badge>, sortValue: (r) => ORDER_STATUS_LABELS[r.status] },
  { key: "dueDate", header: "موعد تحویل", sortValue: (r) => r.dueDate },
  { key: "items", header: "اقلام", render: (r) => toFaDigits(r.items), sortValue: (r) => r.items },
  { key: "total", header: "مبلغ کل", render: (r) => formatRial(r.total), sortValue: (r) => r.total },
];

interface Props {
  rows: OrderRow[];
  pageSize?: number;
  searchable?: boolean;
  toolbar?: ReactNode;
}

export function OrdersTable({ rows, pageSize = 8, searchable = true, toolbar }: Props) {
  return (
    <DataTable
      columns={COLUMNS}
      rows={rows}
      rowKey={(r) => r.id}
      pageSize={pageSize}
      toolbar={toolbar}
      searchText={searchable ? (r) => `${r.id} ${r.customer} ${ORDER_STATUS_LABELS[r.status]}` : undefined}
      searchPlaceholder="جستجو در شماره، مشتری یا وضعیت…"
    />
  );
}

"""خروجی Excel (xlsx) و CSV گزارش‌ها؛ همان ردیف‌های گزارش JSON، با سرستون فارسی."""
import csv
import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font

from app.services.inventory import fmt

TITLES = {"sales": "گزارش فروش", "production": "گزارش تولید", "inventory": "گزارش انبار"}


def _yes(flag: bool) -> str:
    return "بله" if flag else "خیر"


def table(kind: str, report: dict) -> tuple[list[str], list[list]]:
    rows = report["rows"]
    if kind == "sales":
        return (
            ["شمارهٔ سفارش", "مشتری", "تاریخ تحویل (میلادی)", "تاریخ تحویل (شمسی)", "تعداد تحویل‌شده", "مبلغ (ریال)"],
            [[r["order_id"], r["customer_name"], r["delivered_date"], r["delivered_date_jalali"], r["qty"], r["amount"]] for r in rows],
        )
    if kind == "production":
        return (
            ["مرحله", "سالم", "معیوب", "ضایعات", "کل قطعات پردازش‌شده", "نرخ ضایعات"],
            [[r["name"], r["good"], r["defective"], r["scrap"], r["processed"], r["waste_rate"]] for r in rows],
        )
    if kind == "inventory":
        return (
            ["ماده", "واحد", "موجودی ابتدای بازه", "رسید", "حواله", "برگشت", "اصلاح", "موجودی پایان بازه", "حداقل موجودی", "زیر حداقل", "ارزش رسیدها (ریال)"],
            [[r["name"], r["unit"], r["opening"], r["receipts"], r["issues"], r["returns"], r["adjustments"], r["closing"],
              r["min_stock"], _yes(r["below_min"]), r["receipts_value"]] for r in rows],
        )
    raise ValueError(kind)


def _csv_cell(value):
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return fmt(value)
    return value


def to_csv(headers: list[str], rows: list[list]) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(headers)
    for row in rows:
        writer.writerow([_csv_cell(v) for v in row])
    return ("\ufeff" + out.getvalue()).encode("utf-8")  # BOM تا Excel ویندوز فارسی را درست باز کند


def _xlsx_cell(value):
    return float(value) if isinstance(value, Decimal) else value


def to_xlsx(title: str, headers: list[str], rows: list[list]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for row in rows:
        ws.append([_xlsx_cell(v) for v in row])
    for column in ws.columns:
        ws.column_dimensions[column[0].column_letter].width = max(12, min(40, max(len(str(c.value or "")) for c in column) + 2))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()

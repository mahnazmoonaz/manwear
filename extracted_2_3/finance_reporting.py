"""گزارش مالی (spec بخش‌های ۸.۲ و ۹): فروش، هزینه، سود، جریان نقدی و بدهی‌ها.

مبنا: فقط سندهای «مؤثر» (approved و void‌شدهٔ قبلاً تأییدشده، همراه سند معکوس) با تاریخ سند (entry_date) در بازهٔ
[from، to] شامل هر دو سر. به «اکنون» وابسته نیست، پس با همان بازه همیشه همان عدد برمی‌گردد.

  فروش          = Σ income مؤثر            هزینه = Σ expense مؤثر           سود = فروش − هزینه
  جریان نقدی    = ورودی (receipt) − خروجی (payment)
  بدهی‌ها       = مانده حساب‌ها تا پایان بازه (as_of = to): مطالبات از مشتریان بدهکار، بدهی به تأمین‌کنندگان طلبکار
  پیش‌نویس‌ها    = در هیچ عددی نمی‌آیند؛ فقط شمار و جمع‌شان برای شفافیت گزارش می‌شود.
"""
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.timeutil import MAX_RANGE_DAYS
from app.models import Customer, FinancialEntry, Supplier
from app.services import finance

BASIS = "سندهای مالی تأییدشده (و ابطال/اصلاح‌شده با سند معکوس) بر اساس تاریخ سند؛ پیش‌نویس‌ها حساب نمی‌شوند."
NO_CUSTOMER = "بدون مشتری"
NO_SUPPLIER = "بدون تأمین‌کننده"


def check_range(date_from: date, date_to: date) -> None:
    if date_to < date_from:
        raise AppError(422, "invalid_range", "تاریخ پایان نباید قبل از تاریخ شروع باشد.")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise AppError(422, "range_too_long", f"بازهٔ گزارش نباید بیشتر از {MAX_RANGE_DAYS} روز باشد.")


def _range_conditions(date_from: date, date_to: date) -> list:
    return [FinancialEntry.entry_date >= date_from, FinancialEntry.entry_date <= date_to]


def _totals_by_type(db: Session, conditions: list) -> dict[str, int]:
    rows = db.execute(
        select(FinancialEntry.type, func.coalesce(func.sum(finance._signed()), 0))
        .where(finance._effective_clause(), *conditions).group_by(FinancialEntry.type)
    ).all()
    return {t: int(v) for t, v in rows}


def _grouped(db: Session, type_: str, column, model, empty_name: str, conditions: list) -> list[dict]:
    rows = db.execute(
        select(column, model.name, func.coalesce(func.sum(finance._signed()), 0))
        .select_from(FinancialEntry).outerjoin(model, model.id == column)
        .where(finance._effective_clause(), FinancialEntry.type == type_, *conditions)
        .group_by(column, model.name)
    ).all()
    items = [{"party_id": pid, "name": name or empty_name, "amount": int(total)} for pid, name, total in rows if int(total) != 0]
    return sorted(items, key=lambda x: (-x["amount"], x["name"]))


def _balances(db: Session, party: str, as_of: date) -> list[dict]:
    """مانده حساب (بدهکار − بستانکار) هر طرف‌حساب تا تاریخ as_of؛ همان منطق finance.accounts ولی وابسته به تاریخ."""
    column, model, side_map = finance.PARTIES[party]
    debit, credit = finance._side_sum(side_map, "debit"), finance._side_sum(side_map, "credit")
    rows = db.execute(
        select(model.id, model.name, debit, credit).join(FinancialEntry, column == model.id)
        .where(finance._effective_clause(), FinancialEntry.type.in_(list(side_map)), FinancialEntry.entry_date <= as_of)
        .group_by(model.id, model.name)
    ).all()
    return [{"party_id": r[0], "name": r[1], "balance": int(r[2]) - int(r[3])} for r in rows if int(r[2]) != int(r[3])]


def draft_stats(db: Session, date_from: date, date_to: date) -> tuple[int, int]:
    count, amount = db.execute(
        select(func.count(), func.coalesce(func.sum(FinancialEntry.amount), 0))
        .where(FinancialEntry.status == "draft", *_range_conditions(date_from, date_to))
    ).one()
    return int(count), int(amount)


def effective_count(db: Session, date_from: date, date_to: date) -> int:
    return int(db.scalar(
        select(func.count()).select_from(FinancialEntry)
        .where(finance._effective_clause(), FinancialEntry.reversal_of_id.is_(None), *_range_conditions(date_from, date_to))
    ) or 0)


def report(db: Session, date_from: date, date_to: date) -> dict:
    check_range(date_from, date_to)
    cond = _range_conditions(date_from, date_to)
    totals = _totals_by_type(db, cond)
    sales, expenses = totals.get("income", 0), totals.get("expense", 0)
    cash_in, cash_out = totals.get("receipt", 0), totals.get("payment", 0)
    customers = _balances(db, "customer", date_to)
    suppliers = _balances(db, "supplier", date_to)
    receivable = sorted(({"party_id": c["party_id"], "name": c["name"], "amount": c["balance"]} for c in customers if c["balance"] > 0), key=lambda x: (-x["amount"], x["name"]))
    payable = sorted(({"party_id": s["party_id"], "name": s["name"], "amount": -s["balance"]} for s in suppliers if s["balance"] < 0), key=lambda x: (-x["amount"], x["name"]))
    drafts, draft_amount = draft_stats(db, date_from, date_to)
    return {
        "date_from": date_from, "date_to": date_to, "as_of": date_to, "basis": BASIS,
        "summary": {
            "sales": sales, "expenses": expenses, "profit": sales - expenses,
            "cash_in": cash_in, "cash_out": cash_out, "net_cash": cash_in - cash_out,
            "receivables": sum(x["amount"] for x in receivable), "payables": sum(x["amount"] for x in payable),
            "draft_count": drafts, "draft_amount": draft_amount,
        },
        "sales_by_customer": _grouped(db, "income", FinancialEntry.customer_id, Customer, NO_CUSTOMER, cond),
        "expenses_by_supplier": _grouped(db, "expense", FinancialEntry.supplier_id, Supplier, NO_SUPPLIER, cond),
        "receivable_accounts": receivable, "payable_accounts": payable,
    }


def table(rep: dict) -> tuple[list[str], list[list]]:
    """ردیف‌های خروجی Excel/CSV (همان اعداد گزارش JSON)."""
    s = rep["summary"]
    rows: list[list] = [
        ["خلاصه", "فروش", s["sales"]], ["خلاصه", "هزینه", s["expenses"]], ["خلاصه", "سود (فروش − هزینه)", s["profit"]],
        ["جریان نقدی", "ورودی (دریافت‌ها)", s["cash_in"]], ["جریان نقدی", "خروجی (پرداخت‌ها)", s["cash_out"]], ["جریان نقدی", "خالص", s["net_cash"]],
        ["بدهی‌ها", "مطالبات از مشتریان (تا پایان بازه)", s["receivables"]], ["بدهی‌ها", "بدهی به تأمین‌کنندگان (تا پایان بازه)", s["payables"]],
        ["پیش‌نویس (حساب نشده)", f"{s['draft_count']} سند", s["draft_amount"]],
    ]
    for key, section in (("sales_by_customer", "فروش به تفکیک مشتری"), ("expenses_by_supplier", "هزینه به تفکیک تأمین‌کننده"),
                         ("receivable_accounts", "مشتریان بدهکار"), ("payable_accounts", "تأمین‌کنندگان طلبکار")):
        rows += [[section, x["name"], x["amount"]] for x in rep[key]]
    return ["بخش", "شرح", "مبلغ (ریال)"], rows

"""ابزارهای فقط‌خواندنی دستیار (بخش ۱۰.۲ spec).

قواعد: هیچ نوشتنی در دیتابیس؛ هیچ SQL آزاد؛ پارامترها محدود و اعتبارسنجی‌شده؛
هر ابزار فقط برای کاربری که مجوز مربوط را دارد در دسترس است؛ خروجی شامل زمان داده (as_of) و
شناسهٔ رکوردها (records) است. هیچ رمز یا داده نامرتبط (کاربران، هش‌ها) برگردانده نمی‌شود.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import jalali
from app.core.timeutil import local_today
from app.models import Customer, Order, ProductionRun, User
from app.services import auth as auth_service
from app.services import finance_reporting, inventory, planning, production, reporting
from app.services import marketing as marketing_service

MAX_LIMIT = 20
MAX_RANGE_DAYS = 366


class ToolError(Exception):
    """پارامتر نامعتبر یا دسترسی ممنوع؛ پیام فارسی به مدل برمی‌گردد."""


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    parameters: dict  # JSON-schema
    permissions: tuple[str, ...]
    fn: Callable[[Session, User, dict], dict]

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": self.parameters}}


def jsonable(value):
    if isinstance(value, Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def _result(data: dict, records: list[tuple[str, int]]) -> dict:
    return {
        "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "data": jsonable(data),
        "records": [{"entity": e, "id": i} for e, i in dict.fromkeys(records)],
    }


def _limit(args: dict) -> int:
    value = args.get("limit", 10)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= MAX_LIMIT:
        raise ToolError(f"limit باید عدد صحیح بین ۱ و {MAX_LIMIT} باشد.")
    return value


def _int(args: dict, key: str) -> int:
    value = args.get(key)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ToolError(f"{key} باید عدد صحیح مثبت باشد.")
    return value


def _date(args: dict, key: str, default: date) -> date:
    raw = args.get(key)
    if raw is None:
        return default
    try:
        return date.fromisoformat(str(raw))
    except ValueError:
        raise ToolError(f"{key} باید تاریخ میلادی به شکل YYYY-MM-DD باشد.") from None


def _range(args: dict) -> tuple[date, date]:
    today = local_today()
    start, end = _date(args, "date_from", today - timedelta(days=30)), _date(args, "date_to", today)
    if end < start:
        raise ToolError("date_to نباید قبل از date_from باشد.")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise ToolError(f"بازه نباید بیشتر از {MAX_RANGE_DAYS} روز باشد.")
    return start, end


def _dates(start: date, end: date) -> dict:
    return {"date_from": start, "date_to": end, "date_from_jalali": jalali.format_jalali(start), "date_to_jalali": jalali.format_jalali(end)}


# ---------- ابزارها ----------

OPEN_STATUSES = ("draft", "pending_approval", "approved", "materials_check", "waiting_purchase", "materials_allocated", "in_production", "qc", "rework", "ready")


def get_orders(db: Session, user: User, args: dict) -> dict:
    limit = _limit(args)
    status = args.get("status")
    conds = []
    if status is not None:
        if status not in inventory_statuses():
            raise ToolError("وضعیت سفارش معتبر نیست.")
        conds.append(Order.status == status)
    if args.get("overdue_only"):
        conds += [Order.status.in_(OPEN_STATUSES), Order.due_date < local_today()]
    rows = db.execute(
        select(Order, Customer.name).join(Customer, Customer.id == Order.customer_id).where(*conds).order_by(Order.due_date, Order.id).limit(limit)
    ).all()
    today = local_today()
    items = [
        {
            "order_id": o.id, "customer_name": name, "status": o.status, "total_price": o.total_price,
            "due_date": o.due_date, "due_date_jalali": jalali.format_jalali(o.due_date) if o.due_date else None,
            "overdue": bool(o.due_date and o.due_date < today and o.status in OPEN_STATUSES),
        }
        for o, name in rows
    ]
    return _result({"orders": items, "count": len(items)}, [("order", i["order_id"]) for i in items])


def inventory_statuses() -> tuple[str, ...]:
    from app.models.orders import ORDER_STATUSES
    return ORDER_STATUSES


def get_stock(db: Session, user: User, args: dict) -> dict:
    limit = _limit(args)
    q = args.get("material_name")
    if q is not None and (not isinstance(q, str) or len(q) > 100):
        raise ToolError("material_name باید متن کوتاه باشد.")
    rows, total = inventory.list_stock(db, q=q, below_min=bool(args.get("below_min_only")), is_active=True, limit=limit, offset=0)
    items = [
        {k: r[k] for k in ("material_id", "name", "unit", "stock", "reserved", "available", "min_stock", "below_min")} for r in rows
    ]
    return _result({"materials": items, "count": len(items), "total_matching": total}, [("material", i["material_id"]) for i in items])


def get_material_needs(db: Session, user: User, args: dict) -> dict:
    order_id = _int(args, "order_id")
    try:
        view = planning.preview_needs(db, order_id)
    except Exception as exc:  # سفارش پیدا نشد و مانند آن؛ جزئیات فنی به مدل نمی‌رود
        raise ToolError(getattr(exc, "message", "سفارش پیدا نشد.")) from None
    lines = [
        {k: line[k] for k in ("material_id", "material_name", "unit", "required", "stock", "reserved_by_others", "available", "shortfall") if k in line}
        for line in view["lines"]
    ]
    records = [("order", order_id)] + [("material", ln["material_id"]) for ln in lines if "material_id" in ln]
    return _result({"order_id": order_id, "status": view["status"], "sufficient": view["sufficient"], "lines": lines}, records)


def get_production_status(db: Session, user: User, args: dict) -> dict:
    limit = _limit(args)
    conds = []
    if "order_id" in args:
        conds.append(ProductionRun.order_id == _int(args, "order_id"))
    runs = db.scalars(select(ProductionRun).where(*conds).order_by(ProductionRun.id.desc()).limit(limit)).all()
    items, records = [], []
    for run in runs:
        led = production.ledger(db, run)
        items.append({
            "run_id": run.id, "order_id": run.order_id, "status": run.status, "ordered_qty": led["ordered_qty"],
            "final_good": led["final_good"], "outstanding_defects": led["outstanding_defects"], "waste_rate": led["waste_rate"],
            "stages": [{k: s[k] for k in ("code", "name", "input", "good", "defective", "scrap", "wip")} for s in led["stages"]],
        })
        records += [("production_run", run.id), ("order", run.order_id)]
    return _result({"runs": items, "count": len(items)}, records)


def get_sales_summary(db: Session, user: User, args: dict) -> dict:
    start, end = _range(args)
    rep = reporting.sales_report(db, start, end)
    top = rep["by_product"][:10]
    return _result({**_dates(start, end), "summary": rep["summary"], "top_products": top}, [("order", r["order_id"]) for r in rep["rows"][:50]])


def get_financial_summary(db: Session, user: User, args: dict) -> dict:
    start, end = _range(args)
    rep = finance_reporting.report(db, start, end)
    return _result(
        {**_dates(start, end), "summary": rep["summary"], "top_receivables": rep["receivable_accounts"][:5], "top_payables": rep["payable_accounts"][:5]},
        [("customer", r["party_id"]) for r in rep["receivable_accounts"][:5]] + [("supplier", r["party_id"]) for r in rep["payable_accounts"][:5]],
    )


def get_customers_summary(db: Session, user: User, args: dict) -> dict:
    start, end = _range(args)
    a = marketing_service.sales_analysis(db, start, end)
    repeat = a["repeat_customers"][:MAX_LIMIT]
    return _result(
        {**_dates(start, end), "repeat_customers": repeat, "top_products": a["top_products"][:5], "leads_total": a["leads_total"], "lead_conversion_rate": a["lead_conversion_rate"]},
        [("customer", c["customer_id"]) for c in repeat],
    )


_DATE_PROPS = {
    "date_from": {"type": "string", "description": "تاریخ میلادی YYYY-MM-DD (پیش‌فرض ۳۰ روز قبل)"},
    "date_to": {"type": "string", "description": "تاریخ میلادی YYYY-MM-DD (پیش‌فرض امروز)"},
}
_LIMIT = {"limit": {"type": "integer", "description": f"حداکثر {MAX_LIMIT}"}}

TOOLS: dict[str, Tool] = {t.name: t for t in (
    Tool("get_orders", "فهرست سفارش‌ها (وضعیت، مشتری، موعد، تأخیر)", {"type": "object", "properties": {"status": {"type": "string"}, "overdue_only": {"type": "boolean"}, **_LIMIT}}, ("order:read",), get_orders),
    Tool("get_stock", "موجودی مواد اولیه، رزرو، قابل‌استفاده و هشدار حداقل", {"type": "object", "properties": {"material_name": {"type": "string"}, "below_min_only": {"type": "boolean"}, **_LIMIT}}, ("stock:read",), get_stock),
    Tool("get_material_needs", "نیاز مواد و کسری یک سفارش (فقط محاسبه)", {"type": "object", "properties": {"order_id": {"type": "integer"}}, "required": ["order_id"]}, ("order:read", "stock:read"), get_material_needs),
    Tool("get_production_status", "وضعیت مراحل تولید، ضایعات و عیب‌های بی‌تکلیف", {"type": "object", "properties": {"order_id": {"type": "integer"}, **_LIMIT}}, ("production:read",), get_production_status),
    Tool("get_sales_summary", "خلاصه فروش (سفارش‌های تحویل‌شده) و پرفروش‌ترین محصولات در بازه", {"type": "object", "properties": _DATE_PROPS}, ("report:sales",), get_sales_summary),
    Tool("get_financial_summary", "خلاصه مالی: فروش، هزینه، سود، جریان نقدی، مطالبات و بدهی‌ها", {"type": "object", "properties": _DATE_PROPS}, ("report:finance",), get_financial_summary),
    Tool("get_customers_summary", "مشتریان تکراری، پرفروش‌ترین محصولات و نرخ تبدیل سرنخ", {"type": "object", "properties": _DATE_PROPS}, ("report:sales", "customer:read"), get_customers_summary),
)}


def tools_for(db: Session, user: User) -> list[Tool]:
    return [t for t in TOOLS.values() if all(auth_service.has_permission(db, user, p) for p in t.permissions)]


def run_tool(db: Session, user: User, name: str, args: dict) -> dict:
    """اجرای ابزار؛ خطا همیشه به‌صورت {error} برمی‌گردد تا مدل بتواند اصلاح کند."""
    tool = TOOLS.get(name)
    if tool is None:
        return {"error": "ابزار ناشناخته است."}
    if not all(auth_service.has_permission(db, user, p) for p in tool.permissions):
        return {"error": "کاربر فعلی به این داده دسترسی ندارد."}
    if not isinstance(args, dict):
        return {"error": "آرگومان‌ها باید شیء JSON باشند."}
    try:
        return tool.fn(db, user, args)
    except ToolError as exc:
        return {"error": str(exc)}

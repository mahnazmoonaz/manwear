"""گزارش‌های عددی فروش، تولید و انبار + داشبورد مدیر (بخش‌های ۹ و ۱۳ spec).

قابل‌بازتولید بودن: هر گزارش فقط به بازهٔ [from، to] (روزهای کامل به وقت ایران) و رکوردهای
ثبت‌شده در همان بازه وابسته است؛ به «اکنون» وابسته نیست. دفتر حرکات فقط‌افزودنی و سفارش
تحویل‌شده تغییرناپذیر است، پس با همان بازه همیشه همان عدد برمی‌گردد.

  فروش      = Σ (تعداد تحویل‌شده × قیمت واحد) سفارش‌هایی که در بازه تحویل شده‌اند
  تولید     = جمع سالم/معیوب/ضایعات ثبت‌شده در بازه؛ نرخ ضایعات = (معیوب + ضایعات) ÷ کل قطعات پردازش‌شده
  انبار     = موجودی ابتدای بازه + رسید − حواله + برگشت ± اصلاح = موجودی پایان بازه (از جمع حرکات)
"""
from collections import OrderedDict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import and_, case, exists, func, select
from sqlalchemy.orm import Session

from app.core import jalali
from app.core.errors import AppError
from app.core.timeutil import MAX_RANGE_DAYS, day_range_utc, local_date, local_today
from app.models import (
    Customer, FinancialEntry, Material, MaterialMove, Order, OrderItem, Product, ProductMove, ProductionLog,
    ProductionRun, ProductionStep, ProductVariant, PurchaseOrder, QualityCheck, User,
)
from app.services import auth as auth_service
from app.services import inventory

ZERO = Decimal("0")
PIPELINE = ["cutting", "sewing", "ironing", "packaging", "qc"]


def _range(date_from: date, date_to: date):
    if date_to < date_from:
        raise AppError(422, "invalid_range", "تاریخ پایان نباید قبل از تاریخ شروع باشد.")
    if (date_to - date_from).days + 1 > MAX_RANGE_DAYS:
        raise AppError(422, "range_too_long", f"بازهٔ گزارش نباید بیشتر از {MAX_RANGE_DAYS} روز باشد.")
    return day_range_utc(date_from, date_to)


def _d(value) -> Decimal:
    return Decimal(value or 0)


def _rate(numerator, denominator) -> float | None:
    return round(float(numerator) / float(denominator), 4) if denominator else None


def _round_int(value) -> int:
    return int(_d(value).quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------- فروش ----------

def sales_report(db: Session, date_from: date, date_to: date) -> dict:
    start, end = _range(date_from, date_to)
    rows = db.execute(
        select(Order.id, Customer.name, Order.delivered_at, ProductMove.qty, OrderItem.unit_price, Product.name, ProductVariant.sku)
        .join(Customer, Customer.id == Order.customer_id)
        .join(ProductMove, and_(ProductMove.ref_type == "order", ProductMove.ref_id == Order.id, ProductMove.type == "delivery"))
        .join(OrderItem, and_(OrderItem.order_id == Order.id, OrderItem.variant_id == ProductMove.variant_id))
        .join(ProductVariant, ProductVariant.id == ProductMove.variant_id)
        .join(Product, Product.id == ProductVariant.product_id)
        .where(Order.delivered_at >= start, Order.delivered_at < end)
        .order_by(Order.delivered_at, Order.id, ProductVariant.id)
    ).all()
    orders: "OrderedDict[int, dict]" = OrderedDict()
    products: dict[str, dict] = {}
    for order_id, customer, delivered_at, qty, unit_price, product, _sku in rows:
        qty = -int(qty)  # حرکت تحویل منفی است
        day = local_date(delivered_at)
        o = orders.setdefault(order_id, {
            "order_id": order_id, "customer_name": customer, "delivered_date": day.isoformat(),
            "delivered_date_jalali": jalali.format_jalali(day), "qty": 0, "amount": 0,
        })
        o["qty"] += qty
        o["amount"] += qty * unit_price
        p = products.setdefault(product, {"product_name": product, "qty": 0, "amount": 0})
        p["qty"] += qty
        p["amount"] += qty * unit_price
    received = db.scalar(
        select(func.coalesce(func.sum(FinancialEntry.amount), 0)).where(
            FinancialEntry.type == "receipt", FinancialEntry.status != "void",
            FinancialEntry.entry_date >= date_from, FinancialEntry.entry_date <= date_to,
        )
    )
    return {
        "date_from": date_from, "date_to": date_to,
        "summary": {
            "orders_count": len(orders), "delivered_qty": sum(o["qty"] for o in orders.values()),
            "sales_amount": sum(o["amount"] for o in orders.values()), "received_amount": int(received),
        },
        "rows": list(orders.values()),
        "by_product": sorted(products.values(), key=lambda p: (-p["amount"], p["product_name"])),
    }


# ---------- تولید ----------

def production_report(db: Session, date_from: date, date_to: date) -> dict:
    start, end = _range(date_from, date_to)
    sums = {
        code: (int(g), int(d), int(s))
        for code, g, d, s in db.execute(
            select(ProductionStep.code, func.sum(ProductionLog.good_qty), func.sum(ProductionLog.defective_qty), func.sum(ProductionLog.scrap_qty))
            .join(ProductionStep, ProductionStep.id == ProductionLog.step_id)
            .where(ProductionLog.at >= start, ProductionLog.at < end).group_by(ProductionStep.code)
        )
    }
    names = {s.code: s.name for s in db.scalars(select(ProductionStep))}
    steps = []
    for code in PIPELINE:
        g, d, s = sums.get(code, (0, 0, 0))
        processed = g + d + s
        steps.append({
            "code": code, "name": names.get(code, code), "good": g, "defective": d, "scrap": s,
            "processed": processed, "waste_rate": _rate(d + s, processed),
        })
    production = [x for x in steps if x["code"] != "qc"]
    qc = {
        result: n for result, n in db.execute(
            select(QualityCheck.result, func.count()).where(QualityCheck.created_at >= start, QualityCheck.created_at < end).group_by(QualityCheck.result)
        )
    }
    finished = db.execute(
        select(func.coalesce(func.sum(ProductMove.qty), 0), func.count(func.distinct(ProductMove.ref_id)))
        .where(ProductMove.type == "production_in", ProductMove.ref_type == "production_run",
               ProductMove.created_at >= start, ProductMove.created_at < end)
    ).one()
    started = db.scalar(select(func.count()).select_from(ProductionRun).where(ProductionRun.created_at >= start, ProductionRun.created_at < end))
    processed_total = sum(x["processed"] for x in production)
    return {
        "date_from": date_from, "date_to": date_to,
        "summary": {
            "runs_started": started, "completed_runs": int(finished[1]), "finished_goods": int(finished[0]),
            "qc_pass": qc.get("pass", 0), "qc_fail": qc.get("fail", 0), "processed": processed_total,
            "defective": sum(x["defective"] for x in production), "scrap": sum(x["scrap"] for x in production),
            "waste_rate": _rate(sum(x["defective"] + x["scrap"] for x in production), processed_total),
        },
        "rows": steps,
    }


# ---------- انبار ----------

def inventory_report(db: Session, date_from: date, date_to: date) -> dict:
    start, end = _range(date_from, date_to)
    inside = and_(MaterialMove.created_at >= start, MaterialMove.created_at < end)

    def total(*conditions):
        return func.coalesce(func.sum(case((and_(*conditions), MaterialMove.qty), else_=0)), 0)

    agg = {
        row[0]: row[1:]
        for row in db.execute(
            select(
                MaterialMove.material_id,
                total(MaterialMove.created_at < start),
                total(inside, MaterialMove.type == "receipt"),
                total(inside, MaterialMove.type == "issue"),
                total(inside, MaterialMove.type == "return"),
                total(inside, MaterialMove.type == "adjust"),
                total(MaterialMove.created_at < end),
                func.coalesce(func.sum(case((and_(inside, MaterialMove.type == "receipt"), MaterialMove.qty * func.coalesce(MaterialMove.unit_cost, 0)), else_=0)), 0),
            ).where(MaterialMove.created_at < end).group_by(MaterialMove.material_id)
        )
    }
    rows, value = [], 0
    for m in db.scalars(select(Material).order_by(Material.name, Material.id)):
        opening, receipts, issues, returns, adjustments, closing, receipts_value = agg.get(m.id, (ZERO,) * 7)
        active_in_range = any(_d(x) != 0 for x in (opening, receipts, issues, returns, adjustments))
        if not (m.is_active or active_in_range):
            continue
        rv = _round_int(receipts_value)
        value += rv
        rows.append({
            "material_id": m.id, "name": m.name, "unit": m.unit, "opening": _d(opening), "receipts": _d(receipts),
            "issues": -_d(issues), "returns": _d(returns), "adjustments": _d(adjustments), "closing": _d(closing),
            "min_stock": m.min_stock, "below_min": _d(closing) < m.min_stock, "receipts_value": rv,
        })
    return {
        "date_from": date_from, "date_to": date_to,
        "summary": {"materials_count": len(rows), "below_min_count": sum(1 for r in rows if r["below_min"]), "receipts_value": value},
        "rows": rows,
    }


# ---------- داشبورد مدیر ----------

OPEN_EXCLUDED = ("draft", "closed", "cancelled")
IN_PRODUCTION = ("in_production", "qc", "rework")
NOT_DELIVERED_OPEN = ("pending_approval", "approved", "materials_check", "waiting_purchase", "materials_allocated",
                      "in_production", "qc", "rework", "ready")


def _alert(code: str, level: str, title: str, count: int, items: list[dict]) -> dict:
    return {"code": code, "level": level, "title": title, "count": count, "items": items}


def dashboard(db: Session, user: User, today: date | None = None) -> dict:
    can = lambda code: auth_service.has_permission(db, user, code)  # noqa: E731
    today = today or local_today()
    month_from, month_to, label = jalali.month_range(today)

    cards = {
        "open_orders": db.scalar(select(func.count()).select_from(Order).where(Order.status.not_in(OPEN_EXCLUDED))),
        "in_production": db.scalar(select(func.count()).select_from(Order).where(Order.status.in_(IN_PRODUCTION))),
        "low_stock": None, "month_sales": None, "month_orders": None,
    }
    alerts: list[dict] = []

    overdue = db.execute(
        select(Order.id, Customer.name, Order.due_date).join(Customer, Customer.id == Order.customer_id)
        .where(Order.status.in_(NOT_DELIVERED_OPEN), Order.due_date < today).order_by(Order.due_date, Order.id)
    ).all()
    if overdue:
        alerts.append(_alert("overdue_orders", "danger", "سفارش‌های دارای تأخیر در تحویل", len(overdue), [
            {"label": f"سفارش {oid} — {name} (موعد {jalali.format_jalali(due)})", "path": f"/orders/{oid}"} for oid, name, due in overdue[:5]
        ]))

    if can("stock:read"):
        low, total = inventory.list_stock(db, q=None, below_min=True, is_active=True, limit=5, offset=0)
        cards["low_stock"] = total
        if total:
            alerts.append(_alert("low_stock", "warning", "موجودی مواد کمتر از حداقل است", total, [
                {"label": f"{r['name']}: موجودی {inventory.fmt(r['stock'])} از حداقل {inventory.fmt(r['min_stock'])} {r['unit']}", "path": "/inventory"} for r in low
            ]))

    if can("report:sales"):
        summary = sales_report(db, month_from, month_to)["summary"]
        cards["month_sales"], cards["month_orders"] = summary["sales_amount"], summary["orders_count"]

    waiting = db.execute(select(Order.id, Customer.name).join(Customer, Customer.id == Order.customer_id).where(Order.status == "waiting_purchase").order_by(Order.id)).all()
    if waiting:
        alerts.append(_alert("waiting_purchase", "warning", "سفارش‌های در انتظار خرید مواد", len(waiting), [
            {"label": f"سفارش {oid} — {name}", "path": f"/orders/{oid}"} for oid, name in waiting[:5]
        ]))
    if can("price.approve"):
        pending = db.execute(select(Order.id, Customer.name).join(Customer, Customer.id == Order.customer_id).where(Order.status == "pending_approval").order_by(Order.id)).all()
        if pending:
            alerts.append(_alert("pending_price_approval", "info", "سفارش‌های منتظر تأیید قیمت", len(pending), [
                {"label": f"سفارش {oid} — {name}", "path": f"/orders/{oid}"} for oid, name in pending[:5]
            ]))
    if can("purchase.approve"):
        pos = list(db.scalars(select(PurchaseOrder.id).where(PurchaseOrder.status == "requested").order_by(PurchaseOrder.id)))
        if pos:
            alerts.append(_alert("pending_purchase_approval", "info", "سفارش‌های خرید منتظر تأیید", len(pos), [
                {"label": f"سفارش خرید {pid}", "path": f"/purchasing/orders/{pid}"} for pid in pos[:5]
            ]))
    if can("quality.decide"):
        runs = list(db.scalars(
            select(ProductionRun.id).where(
                ProductionRun.status == "qc",
                exists().where(QualityCheck.run_id == ProductionRun.id, QualityCheck.result == "fail", QualityCheck.decision.is_(None)),
            ).order_by(ProductionRun.id)
        ))
        if runs:
            alerts.append(_alert("pending_quality_decision", "danger", "کنترل کیفیتِ ردشده منتظر تصمیم مدیر", len(runs), [
                {"label": f"تولید {rid}", "path": f"/production/{rid}"} for rid in runs[:5]
            ]))
    return {
        "month": {"from": month_from, "to": month_to, "label": label},
        "cards": cards, "alerts": alerts,
    }

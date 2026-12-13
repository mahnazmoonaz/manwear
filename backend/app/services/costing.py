"""بهای تمام‌شده (بخش ۹ spec) — همه محاسبه‌ها قطعی‌اند و با کد انجام می‌شوند.

  بهای ماده (میانگین موزون رسیدها): جمع (مقدار × قیمت واحد) رسیدها ÷ جمع مقدار رسیدها، تا لحظهٔ همان حواله.
      یعنی رسیدِ بعدیِ گران‌تر یا ارزان‌تر ارزش حواله‌های قبلی را عوض نمی‌کند (قابل بازتولید).
  مواد مصرفی واقعی = حواله‌های سفارش منهای برگشتی‌ها، هرکدام با میانگین موزونِ همان لحظه.
  دستمزد مراحل = Σ (نرخ مرحله در cost_params × تعداد قطعهٔ پردازش‌شده در آن مرحله)؛
      پردازش‌شده = سالم + معیوب + ضایعاتِ ثبت‌شده (دوباره‌کاری هم دوباره دستمزد دارد).
  سربار = درصد از «دستمزد» یا از «مواد» (مبنا در cost_params مشخص می‌شود).
  بهای تمام‌شدهٔ سفارش = مواد + دستمزد + سربار.     بهای هر واحد = بهای تمام‌شده ÷ تعداد سالمِ تحویل‌شده.

گرد کردن: هر ردیف (ماده/مرحله/سربار) و بهای هر واحد به نزدیک‌ترین ریال (ROUND_HALF_UP).
بهای سفارشِ تحویل‌شده در لحظهٔ تحویل ثابت (order_costs) می‌شود تا با تغییر نرخ‌ها بعداً عوض نشود؛
مدیر می‌تواند آگاهانه «محاسبهٔ مجدد» بزند (با ثبت در ممیزی).
"""
from bisect import bisect_right
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    Customer, CostParam, Material, MaterialMove, Order, OrderCost, ProductionLog, ProductionRun, ProductionStep, ProductMove, User,
)
from app.services import audit

ZERO = Decimal(0)
BASE_LABELS = {"labor": "دستمزد", "materials": "مواد"}


def _round(value: Decimal) -> int:
    return int(value.quantize(Decimal(1), rounding=ROUND_HALF_UP))


# ---------- پارامترها ----------

def get_params(db: Session) -> dict:
    steps = list(db.scalars(select(ProductionStep).order_by(ProductionStep.seq)))
    rates = {p.step_id: p.amount for p in db.scalars(select(CostParam).where(CostParam.kind == "labor_rate"))}
    overhead = db.scalar(select(CostParam).where(CostParam.kind == "overhead_percent"))
    return {
        "labor_rates": [{"step_code": s.code, "step_name": s.name, "amount": rates.get(s.id)} for s in steps],
        "overhead": {"percent": overhead.percent, "base": overhead.base} if overhead else None,
    }


def _params_snapshot(params: dict) -> dict:
    return {
        "labor_rates": {r["step_code"]: r["amount"] for r in params["labor_rates"]},
        "overhead": None if params["overhead"] is None else {"percent": str(params["overhead"]["percent"]), "base": params["overhead"]["base"]},
    }


def set_params(db: Session, actor: User, ip: str | None, labor_rates: list[dict], overhead: dict | None) -> dict:
    """ویرایش پارامترها (فقط مدیر): مرحله‌ها و سربارِ ارسال‌شده به‌روز می‌شوند، بقیه دست‌نخورده می‌مانند.
    ردیف‌ها حذف نمی‌شوند؛ برای غیرفعال‌کردن سربار درصد را صفر کنید."""
    steps = {s.code: s for s in db.scalars(select(ProductionStep))}
    codes = [r["step_code"] for r in labor_rates]
    if len(set(codes)) != len(codes):
        raise AppError(422, "duplicate_step", "هر مرحله فقط یک‌بار در درخواست می‌آید.")
    for code in codes:
        if code not in steps:
            raise AppError(422, "step_not_found", f"مرحلهٔ «{code}» وجود ندارد.")

    before = _params_snapshot(get_params(db))
    for item in labor_rates:
        step = steps[item["step_code"]]
        row = db.scalar(select(CostParam).where(CostParam.kind == "labor_rate", CostParam.step_id == step.id))
        if row is None:
            db.add(CostParam(kind="labor_rate", step_id=step.id, amount=item["amount"], created_by=actor.id))
        else:
            row.amount = item["amount"]
    if overhead is not None:
        row = db.scalar(select(CostParam).where(CostParam.kind == "overhead_percent"))
        if row is None:
            db.add(CostParam(kind="overhead_percent", percent=overhead["percent"], base=overhead["base"], created_by=actor.id))
        else:
            row.percent, row.base = overhead["percent"], overhead["base"]
    db.flush()
    after = _params_snapshot(get_params(db))
    if after != before:
        audit.record(db, user_id=actor.id, action="costing.params.update", entity="cost_param", before=before, after=after, ip=ip)
    db.commit()
    return get_params(db)


# ---------- محاسبه ----------

def _receipts(db: Session, material_ids: list[int]) -> dict[int, list[tuple[int, Decimal, int]]]:
    out: dict[int, list] = defaultdict(list)
    for mid, move_id, qty, cost in db.execute(
        select(MaterialMove.material_id, MaterialMove.id, MaterialMove.qty, MaterialMove.unit_cost)
        .where(MaterialMove.material_id.in_(material_ids), MaterialMove.type == "receipt", MaterialMove.unit_cost.is_not(None), MaterialMove.qty > 0)
        .order_by(MaterialMove.id)
    ):
        out[mid].append((move_id, qty, cost))
    return out


def weighted_average_cost(receipts: list[tuple[int, Decimal, int]], upto_move_id: int) -> Decimal | None:
    """میانگین موزون رسیدها تا (و شامل) حرکت upto_move_id؛ بدون رسید ⇒ None."""
    ids = [r[0] for r in receipts]
    cut = bisect_right(ids, upto_move_id)
    qty = sum((r[1] for r in receipts[:cut]), ZERO)
    if qty <= 0:
        return None
    return sum((r[1] * r[2] for r in receipts[:cut]), ZERO) / qty


def compute(db: Session, order_id: int) -> dict:
    """محاسبهٔ زندهٔ بهای تمام‌شدهٔ یک سفارش (بدون نوشتن چیزی)."""
    order = db.get(Order, order_id)
    if order is None:
        raise AppError(404, "order_not_found", "سفارش پیدا نشد.")
    params = get_params(db)
    warnings: list[dict] = []

    # --- مواد مصرفی واقعی ---
    moves = list(db.scalars(
        select(MaterialMove).where(MaterialMove.ref_type == "order", MaterialMove.ref_id == order_id, MaterialMove.type.in_(("issue", "return"))).order_by(MaterialMove.id)
    ))
    per_material: dict[int, list[MaterialMove]] = defaultdict(list)
    for m in moves:
        per_material[m.material_id].append(m)
    receipts = _receipts(db, list(per_material))
    names = {m.id: m for m in db.scalars(select(Material).where(Material.id.in_(list(per_material))))}
    material_lines = []
    for mid in sorted(per_material, key=lambda i: (names[i].name, i)):
        qty, amount, missing = ZERO, ZERO, False
        for m in per_material[mid]:
            avg = weighted_average_cost(receipts.get(mid, []), m.id)
            if avg is None:
                missing = True
                avg = ZERO
            qty += -m.qty
            amount += -m.qty * avg
        line_amount = _round(amount)
        if missing:
            warnings.append({"code": "missing_material_price", "message": f"برای ماده «{names[mid].name}» رسیدِ قیمت‌دار پیش از حواله ثبت نشده؛ بهای آن صفر حساب شد."})
        material_lines.append({
            "material_id": mid, "name": names[mid].name, "unit": names[mid].unit, "qty": float(qty),
            "avg_cost": _round(amount / qty) if qty > 0 else None, "amount": line_amount,
        })
    materials_cost = sum(line["amount"] for line in material_lines)

    # --- دستمزد مراحل ---
    rates = {r["step_code"]: r["amount"] for r in params["labor_rates"]}
    processed = db.execute(
        select(ProductionStep, func.sum(ProductionLog.good_qty + ProductionLog.defective_qty + ProductionLog.scrap_qty))
        .join(ProductionLog, ProductionLog.step_id == ProductionStep.id).join(ProductionRun, ProductionRun.id == ProductionLog.run_id)
        .where(ProductionRun.order_id == order_id).group_by(ProductionStep.id).order_by(ProductionStep.seq)
    ).all()
    labor_lines = []
    for step, qty in processed:
        rate = rates.get(step.code)
        if rate is None:
            warnings.append({"code": "missing_labor_rate", "message": f"نرخ دستمزد مرحلهٔ «{step.name}» تعریف نشده؛ دستمزد آن صفر حساب شد."})
        labor_lines.append({"step_code": step.code, "name": step.name, "rate": rate, "qty": int(qty), "amount": (rate or 0) * int(qty)})
    labor_cost = sum(line["amount"] for line in labor_lines)

    # --- سربار ---
    ov = params["overhead"]
    if ov is None:
        warnings.append({"code": "missing_overhead", "message": "درصد سربار تعریف نشده؛ سربار صفر حساب شد."})
        overhead = {"percent": None, "base": None, "amount": 0}
    else:
        base_amount = labor_cost if ov["base"] == "labor" else materials_cost
        overhead = {"percent": float(ov["percent"]), "base": ov["base"], "amount": _round(Decimal(base_amount) * ov["percent"] / 100)}
    total = materials_cost + labor_cost + overhead["amount"]

    # --- تعداد سالمِ تحویل‌شده (پیش از تحویل: تولیدشده، موقت) ---
    delivered = db.scalar(select(func.coalesce(-func.sum(ProductMove.qty), 0)).where(ProductMove.ref_type == "order", ProductMove.ref_id == order_id, ProductMove.type == "delivery"))
    provisional = int(delivered) == 0
    qty = int(delivered) if not provisional else int(db.scalar(
        select(func.coalesce(func.sum(ProductMove.qty), 0)).join(ProductionRun, ProductionRun.id == ProductMove.ref_id)
        .where(ProductMove.ref_type == "production_run", ProductMove.type == "production_in", ProductionRun.order_id == order_id)
    ))
    unit_cost = _round(Decimal(total) / qty) if qty > 0 else None
    return {
        "order_id": order_id, "frozen": False, "frozen_at": None, "provisional": provisional,
        "materials": material_lines, "labor": labor_lines, "overhead": overhead,
        "materials_cost": materials_cost, "labor_cost": labor_cost, "overhead_cost": overhead["amount"],
        "total_cost": total, "qty": qty, "unit_cost": unit_cost, "warnings": warnings,
    }


# ---------- ثابت‌سازی و گزارش ----------

def _details(report: dict) -> dict:
    return {k: report[k] for k in ("materials", "labor", "overhead", "warnings")}


def _snapshot(cost: OrderCost) -> dict:
    return audit.snapshot(cost)


def freeze(db: Session, actor: User, ip: str | None, order_id: int, *, refresh: bool = False) -> OrderCost | None:
    """بهای سفارش تحویل‌شده را ثابت می‌کند (commit با صدازننده). refresh=True: محاسبهٔ مجدد آگاهانه."""
    existing = db.scalar(select(OrderCost).where(OrderCost.order_id == order_id).with_for_update())
    if existing is not None and not refresh:
        return existing
    report = compute(db, order_id)
    if report["provisional"] or report["qty"] <= 0:
        if existing is None:
            return None  # هنوز چیزی تحویل نشده
        raise AppError(409, "not_delivered", "برای این سفارش تحویلی ثبت نشده است.")
    values = dict(
        materials_cost=report["materials_cost"], labor_cost=report["labor_cost"], overhead_cost=report["overhead_cost"],
        total_cost=report["total_cost"], delivered_qty=report["qty"], unit_cost=report["unit_cost"], details=_details(report),
    )
    if existing is None:
        cost = OrderCost(order_id=order_id, created_by=actor.id, **values)
        db.add(cost)
        db.flush()
        audit.record(db, user_id=actor.id, action="costing.freeze", entity="order_cost", entity_id=cost.id, before=None, after=_snapshot(cost), ip=ip)
        return cost
    before = _snapshot(existing)
    for key, value in values.items():
        setattr(existing, key, value)
    db.flush()
    db.refresh(existing)
    after = _snapshot(existing)
    if {k: v for k, v in after.items() if k != "updated_at"} != {k: v for k, v in before.items() if k != "updated_at"}:
        audit.record(db, user_id=actor.id, action="costing.refresh", entity="order_cost", entity_id=existing.id, before=before, after=after, ip=ip)
    return existing


def _frozen_view(cost: OrderCost) -> dict:
    d = cost.details
    return {
        "order_id": cost.order_id, "frozen": True, "frozen_at": cost.created_at, "provisional": False,
        "materials": d["materials"], "labor": d["labor"], "overhead": d["overhead"],
        "materials_cost": cost.materials_cost, "labor_cost": cost.labor_cost, "overhead_cost": cost.overhead_cost,
        "total_cost": cost.total_cost, "qty": cost.delivered_qty, "unit_cost": cost.unit_cost, "warnings": d["warnings"],
    }


def report(db: Session, order_id: int) -> dict:
    """گزارش بهای تمام‌شدهٔ یک سفارش: ثابت‌شده (بعد از تحویل) یا محاسبهٔ زندهٔ موقت."""
    if db.get(Order, order_id) is None:
        raise AppError(404, "order_not_found", "سفارش پیدا نشد.")
    cost = db.scalar(select(OrderCost).where(OrderCost.order_id == order_id))
    return _frozen_view(cost) if cost is not None else compute(db, order_id)


def refresh(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    if db.get(Order, order_id) is None:
        raise AppError(404, "order_not_found", "سفارش پیدا نشد.")
    freeze(db, actor, ip, order_id, refresh=True)
    db.commit()
    return report(db, order_id)


def list_orders(db: Session, *, limit: int, offset: int) -> tuple[list[dict], int]:
    total = db.scalar(select(func.count()).select_from(OrderCost)) or 0
    rows = db.execute(
        select(OrderCost, Order, Customer.name).join(Order, Order.id == OrderCost.order_id).join(Customer, Customer.id == Order.customer_id)
        .order_by(OrderCost.id.desc()).limit(limit).offset(offset)
    ).all()
    return [
        {
            "order_id": c.order_id, "customer_name": name, "delivered_at": o.delivered_at, "delivered_qty": c.delivered_qty,
            "materials_cost": c.materials_cost, "labor_cost": c.labor_cost, "overhead_cost": c.overhead_cost,
            "total_cost": c.total_cost, "unit_cost": c.unit_cost, "has_warnings": bool(c.details.get("warnings")),
        }
        for c, o, name in rows
    ], total

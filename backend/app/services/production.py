"""تولید و کنترل کیفیت (بخش‌های ۷ و ۹ spec).

مراحل تولید به ترتیب: برش، دوخت، اتو، بسته‌بندی؛ بعد از آن کنترل کیفیت (مرحلهٔ «qc»).
همهٔ شمارش‌ها در سطح کل سفارش است (production_logs نوع محصول ندارد).

حسابداری قطعات (قاعدهٔ spec: سالم + معیوب + ضایعات ≤ ورودی مرحله):
  ورودی مرحلهٔ اول  = تعداد کل سفارش + قطعات دوباره‌کاری‌شدهٔ برگشتی به آن مرحله
  ورودی مرحلهٔ بعد  = مجموع سالمِ مرحلهٔ قبل (+ قطعات برگشتی به همان مرحله)
  ورودی کنترل کیفیت = مجموع سالمِ آخرین مرحله (بسته‌بندی)
  معیوب باقی‌مانده  = جمع معیوب همهٔ مراحل − جمع تکلیف‌های ثبت‌شده (دوباره‌کاری/پذیرش/رد)
  نرخ ضایعات هر مرحله = (معیوب + ضایعات) ÷ ورودی همان مرحله

جریان وضعیت (سفارش ↔ run):
  materials_allocated ─شروع تولید→ in_production ─(همهٔ قطعات مراحل حساب شد)→ qc
  qc ─قبول: ready │ رد: تصمیم مدیر (quality.decide): دوباره‌کاری → rework ─اولین ثبت→ in_production │ پذیرش/رد → ready
"""
from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import (
    Customer, Order, OrderItem, ProductionDisposition, ProductionLog, ProductionRun, ProductionStep, QualityCheck, User,
)
from app.services import audit, inventory
from app.services import auth as auth_service
from app.services import orders as orders_service

RUN_LABELS = {
    "in_progress": "در حال تولید", "qc": "کنترل کیفیت", "rework": "دوباره‌کاری",
    "completed": "تکمیل‌شده", "cancelled": "لغوشده",
}
RUN_TRANSITIONS: dict[str, frozenset[str]] = {
    "in_progress": frozenset({"qc"}),
    "qc": frozenset({"rework", "completed"}),
    "rework": frozenset({"in_progress"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}
OPEN_RUN_STATUSES = ("in_progress", "qc", "rework", "completed")


def require_run_transition(current: str, to: str) -> None:
    if to not in RUN_TRANSITIONS.get(current, frozenset()):
        raise AppError(409, "invalid_transition", f"انتقال تولید از «{RUN_LABELS[current]}» به «{RUN_LABELS[to]}» مجاز نیست.")


# ---------- حسابداری قطعات ----------

def _steps(db: Session) -> tuple[list[ProductionStep], ProductionStep]:
    steps = list(db.scalars(select(ProductionStep).order_by(ProductionStep.seq)))
    qc = next(s for s in steps if s.code == "qc")
    return [s for s in steps if s.code != "qc"], qc


def _ordered_qty(db: Session, order_id: int) -> int:
    return db.scalar(select(func.coalesce(func.sum(OrderItem.qty), 0)).where(OrderItem.order_id == order_id))


def _stage(step: ProductionStep, inp: int, good: int, defective: int, scrap: int) -> dict:
    return {
        "code": step.code, "name": step.name, "step_id": step.id, "input": inp, "good": good,
        "defective": defective, "scrap": scrap, "wip": inp - good - defective - scrap,
        "waste_rate": round((defective + scrap) / inp, 4) if inp > 0 else None,
    }


def ledger(db: Session, run: ProductionRun) -> dict:
    production, qc = _steps(db)
    n = _ordered_qty(db, run.order_id)
    sums = {
        sid: (g, d, s)
        for sid, g, d, s in db.execute(
            select(ProductionLog.step_id, func.sum(ProductionLog.good_qty), func.sum(ProductionLog.defective_qty), func.sum(ProductionLog.scrap_qty))
            .where(ProductionLog.run_id == run.id).group_by(ProductionLog.step_id)
        )
    }
    rework: dict[int, int] = defaultdict(int)
    accepted = rejected = 0
    for kind, step_id, qty in db.execute(
        select(ProductionDisposition.kind, ProductionDisposition.step_id, func.sum(ProductionDisposition.qty))
        .where(ProductionDisposition.run_id == run.id).group_by(ProductionDisposition.kind, ProductionDisposition.step_id)
    ):
        if kind == "rework":
            rework[step_id] += qty
        elif kind == "accept":
            accepted += qty
        else:
            rejected += qty

    stages, prev_good = [], n
    for step in production:
        g, d, s = sums.get(step.id, (0, 0, 0))
        stages.append(_stage(step, prev_good + rework.get(step.id, 0), g, d, s))
        prev_good = g
    g, d, s = sums.get(qc.id, (0, 0, 0))
    qc_stage = _stage(qc, prev_good, g, d, s)
    all_stages = stages + [qc_stage]
    defects = sum(x["defective"] for x in all_stages)
    dispositions = sum(rework.values()) + accepted + rejected
    inputs = sum(x["input"] for x in stages)
    return {
        "ordered_qty": n, "stages": stages, "qc": qc_stage,
        "outstanding_defects": defects - dispositions, "accepted_qty": accepted, "rejected_qty": rejected,
        "final_good": qc_stage["good"] + accepted,
        "production_wip": sum(x["wip"] for x in stages),
        "waste_rate": round(sum(x["defective"] + x["scrap"] for x in stages) / inputs, 4) if inputs > 0 else None,
    }


def _snapshot(db: Session, run: ProductionRun) -> dict:
    led = ledger(db, run)
    return audit.snapshot(run) | {
        "stages": {x["code"]: {k: x[k] for k in ("input", "good", "defective", "scrap", "wip")} for x in led["stages"] + [led["qc"]]},
        "outstanding_defects": led["outstanding_defects"], "final_good": led["final_good"],
    }


def _load_run(db: Session, run_id: int, lock: bool = False) -> ProductionRun:
    stmt = select(ProductionRun).where(ProductionRun.id == run_id)
    if lock:
        stmt = stmt.with_for_update()
    run = db.scalar(stmt)
    if run is None:
        raise AppError(404, "run_not_found", "تولید پیدا نشد.")
    return run


def _set_run_status(db: Session, actor: User, ip: str | None, run: ProductionRun, to: str) -> None:
    require_run_transition(run.status, to)
    before = _snapshot(db, run)
    run.status = to
    db.flush()
    db.refresh(run)
    audit.record(db, user_id=actor.id, action="production_run.status", entity="production_run", entity_id=run.id, before=before, after=_snapshot(db, run), ip=ip)


def _move_order(db: Session, actor: User, ip: str | None, order: Order, to: str, action: str, extra: dict | None = None) -> None:
    orders_service.require_transition(order, to)
    before = orders_service.order_snapshot(db, order)
    order.status = to
    orders_service.finish_change(db, actor, ip, order, action, before, extra, commit=False)


# ---------- شروع تولید ----------

def start_run(db: Session, actor: User, ip: str | None, order_id: int) -> dict:
    order = orders_service.load_order(db, order_id, lock=True)
    if order.status != "materials_allocated":
        raise AppError(
            409, "order_not_ready_for_production",
            f"شروع تولید فقط برای سفارش «{orders_service.STATUS_LABELS['materials_allocated']}» ممکن است "
            f"(وضعیت فعلی: «{orders_service.STATUS_LABELS[order.status]}»).",
        )
    if db.scalar(select(ProductionRun.id).where(ProductionRun.order_id == order_id, ProductionRun.status.in_(OPEN_RUN_STATUSES))):
        raise AppError(409, "run_exists", "برای این سفارش قبلاً تولید شروع شده است.")
    run = ProductionRun(order_id=order_id, status="in_progress", created_by=actor.id)
    db.add(run)
    db.flush()
    audit.record(db, user_id=actor.id, action="production_run.create", entity="production_run", entity_id=run.id, before=None, after=_snapshot(db, run), ip=ip)
    _move_order(db, actor, ip, order, "in_production", "order.start_production", {"run_id": run.id})
    db.commit()
    return {"id": run.id}


# ---------- ثبت نتیجهٔ مرحله ----------

def log_result(db: Session, actor: User, ip: str | None, run_id: int, step_code: str, good: int, defective: int, scrap: int) -> dict:
    run = _load_run(db, run_id, lock=True)
    if run.status not in ("in_progress", "rework"):
        raise AppError(409, "run_not_open", f"ثبت نتیجه برای تولید در وضعیت «{RUN_LABELS[run.status]}» مجاز نیست.")
    production, _ = _steps(db)
    step = next((s for s in production if s.code == step_code), None)
    if step is None:
        raise AppError(422, "invalid_step", "مرحلهٔ انتخاب‌شده معتبر نیست (برش، دوخت، اتو یا بسته‌بندی).")
    if good + defective + scrap <= 0:
        raise AppError(422, "empty_result", "حداقل یکی از مقدارهای سالم، معیوب یا ضایعات باید بیشتر از صفر باشد.")
    stage = next(x for x in ledger(db, run)["stages"] if x["code"] == step_code)
    total = good + defective + scrap
    if total > stage["wip"]:
        raise AppError(
            422, "exceeds_input",
            f"مجموع سالم، معیوب و ضایعات ({total}) از ورودیِ باقی‌ماندهٔ مرحلهٔ «{stage['name']}» ({stage['wip']}) بیشتر است "
            f"(ورودی: {stage['input']}، ثبت‌شدهٔ قبلی: {stage['input'] - stage['wip']}).",
        )

    order = orders_service.load_order(db, run.order_id, lock=True)
    if run.status == "rework":  # اولین ثبت بعد از دوباره‌کاری، تولید را از سر می‌گیرد
        _set_run_status(db, actor, ip, run, "in_progress")
        _move_order(db, actor, ip, order, "in_production", "order.resume_production", {"run_id": run.id})
    entry = ProductionLog(run_id=run.id, step_id=step.id, good_qty=good, defective_qty=defective, scrap_qty=scrap, operator_id=actor.id, created_by=actor.id)
    db.add(entry)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="production.log", entity="production_log", entity_id=entry.id,
        before=None, after=audit.snapshot(entry) | {"step_code": step_code, "wip_before": stage["wip"]}, ip=ip,
    )
    if ledger(db, run)["production_wip"] == 0:  # همهٔ قطعات در همهٔ مراحل حساب شد
        _set_run_status(db, actor, ip, run, "qc")
        _move_order(db, actor, ip, order, "qc", "order.to_qc", {"run_id": run.id})
    db.commit()
    return {"id": run.id}


# ---------- کنترل کیفیت و تصمیم ----------

def _pending_check(db: Session, run_id: int) -> QualityCheck | None:
    return db.scalar(
        select(QualityCheck).where(QualityCheck.run_id == run_id, QualityCheck.result == "fail", QualityCheck.decision.is_(None))
        .order_by(QualityCheck.id.desc())
    )


def _qc_log(db: Session, actor: User, run: ProductionRun, qc_step_id: int, good: int, defective: int) -> None:
    db.add(ProductionLog(run_id=run.id, step_id=qc_step_id, good_qty=good, defective_qty=defective, scrap_qty=0, operator_id=actor.id, created_by=actor.id))
    db.flush()


def _complete(db: Session, actor: User, ip: str | None, run: ProductionRun, order: Order) -> None:
    """پایان تولید: محصول سالم به انبار محصول (production_in) می‌رود و سفارش ready می‌شود."""
    led = ledger(db, run)
    final = led["final_good"]
    _set_run_status(db, actor, ip, run, "completed")
    remaining = final
    for item in db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)):
        take = min(remaining, item.qty)  # اقلام به ترتیب ثبت پر می‌شوند
        if take > 0:
            inventory.record_product_move(db, actor, ip, item.variant_id, take, "production_in", ref_type="production_run", ref_id=run.id)
            remaining -= take
    _move_order(db, actor, ip, order, "ready", "order.ready", {"run_id": run.id, "final_good": final, "waste_rate": led["waste_rate"]})


def record_qc(db: Session, actor: User, ip: str | None, run_id: int, result: str, reason: str | None, defective_qty: int) -> dict:
    run = _load_run(db, run_id, lock=True)
    if run.status != "qc":
        raise AppError(409, "run_not_in_qc", f"کنترل کیفیت فقط برای تولید در وضعیت «{RUN_LABELS['qc']}» ممکن است.")
    if _pending_check(db, run.id) is not None:
        raise AppError(409, "decision_pending", "تصمیم مدیر برای کنترل کیفیتِ ردشده هنوز ثبت نشده است.")
    _, qc_step = _steps(db)
    led = ledger(db, run)
    queue, outstanding = led["qc"]["wip"], led["outstanding_defects"]
    order = orders_service.load_order(db, run.order_id, lock=True)

    if result == "pass":
        if outstanding > 0:
            raise AppError(409, "unresolved_defects", f"{outstanding} قطعهٔ معیوب هنوز تکلیف ندارد؛ کنترل کیفیت را «رد» ثبت کنید تا مدیر تصمیم بگیرد.")
        if queue <= 0:
            raise AppError(409, "nothing_to_inspect", "قطعه‌ای برای کنترل کیفیت وجود ندارد.")
        check = QualityCheck(run_id=run.id, result="pass", reason=reason, created_by=actor.id)
        db.add(check)
        db.flush()
        _qc_log(db, actor, run, qc_step.id, queue, 0)
        audit.record(db, user_id=actor.id, action="quality_check.create", entity="quality_check", entity_id=check.id, before=None, after=audit.snapshot(check) | {"inspected": queue}, ip=ip)
        _complete(db, actor, ip, run, order)
    else:
        if defective_qty > queue:
            raise AppError(422, "defective_exceeds", f"تعداد معیوب ({defective_qty}) از قطعات در صف کنترل کیفیت ({queue}) بیشتر است.")
        if defective_qty == 0 and outstanding == 0:
            raise AppError(422, "no_defects", "برای رد کنترل کیفیت حداقل یک قطعهٔ معیوب لازم است.")
        check = QualityCheck(run_id=run.id, result="fail", reason=reason, created_by=actor.id)
        db.add(check)
        db.flush()
        if queue > 0:
            _qc_log(db, actor, run, qc_step.id, queue - defective_qty, defective_qty)
        audit.record(
            db, user_id=actor.id, action="quality_check.create", entity="quality_check", entity_id=check.id, before=None,
            after=audit.snapshot(check) | {"inspected": queue, "defective": defective_qty, "outstanding_defects": outstanding + defective_qty}, ip=ip,
        )
    db.commit()
    return {"id": run.id}


def decide(db: Session, actor: User, ip: str | None, run_id: int, decision: str, step_code: str | None) -> dict:
    """تصمیم مدیر دربارهٔ همهٔ قطعات معیوب باقی‌مانده (quality.decide)."""
    run = _load_run(db, run_id, lock=True)
    if run.status != "qc":
        raise AppError(409, "run_not_in_qc", f"تصمیم کیفیت فقط برای تولید در وضعیت «{RUN_LABELS['qc']}» ممکن است.")
    check = _pending_check(db, run.id)
    if check is None:
        raise AppError(409, "no_pending_check", "کنترل کیفیتِ ردشده‌ای که منتظر تصمیم باشد وجود ندارد.")
    led = ledger(db, run)
    qty = led["outstanding_defects"]
    if qty <= 0:
        raise AppError(409, "no_pending_check", "قطعهٔ معیوبی که منتظر تصمیم باشد وجود ندارد.")

    step_id = None
    if decision == "rework":
        production, _ = _steps(db)
        step = next((s for s in production if s.code == step_code), None) if step_code else None
        if step is None:
            raise AppError(422, "step_required", "برای دوباره‌کاری مرحلهٔ بازگشت (برش، دوخت، اتو یا بسته‌بندی) را انتخاب کنید.")
        step_id = step.id
    elif decision == "reject" and led["final_good"] <= 0:
        raise AppError(409, "no_good_pieces", "با رد همهٔ قطعات هیچ قطعهٔ سالمی نمی‌ماند؛ دوباره‌کاری یا پذیرش را انتخاب کنید.")

    order = orders_service.load_order(db, run.order_id, lock=True)
    before = audit.snapshot(check)
    db.add(ProductionDisposition(run_id=run.id, check_id=check.id, kind=decision, step_id=step_id, qty=qty, created_by=actor.id))
    check.decision = decision
    check.decided_by = actor.id
    db.flush()
    db.refresh(check)
    audit.record(
        db, user_id=actor.id, action="quality_check.decide", entity="quality_check", entity_id=check.id, before=before,
        after=audit.snapshot(check) | {"qty": qty, "step_code": step_code}, ip=ip,
    )
    if decision == "rework":
        _set_run_status(db, actor, ip, run, "rework")
        _move_order(db, actor, ip, order, "rework", "order.rework", {"run_id": run.id, "qty": qty, "step_code": step_code})
    else:
        _complete(db, actor, ip, run, order)
    db.commit()
    return {"id": run.id}


# ---------- خواندن ----------

def _name(user: User | None) -> str | None:
    return (user.full_name or user.username) if user else None


def get_run(db: Session, user: User, run_id: int) -> dict:
    run = _load_run(db, run_id)
    order = db.get(Order, run.order_id)
    led = ledger(db, run)
    checks = db.scalars(select(QualityCheck).where(QualityCheck.run_id == run.id).order_by(QualityCheck.id))
    logs = db.execute(
        select(ProductionLog, ProductionStep, User).join(ProductionStep, ProductionStep.id == ProductionLog.step_id)
        .outerjoin(User, User.id == ProductionLog.operator_id).where(ProductionLog.run_id == run.id)
        .order_by(ProductionLog.id.desc()).limit(50)
    ).all()
    pending = _pending_check(db, run.id) is not None
    can = lambda code: auth_service.has_permission(db, user, code)  # noqa: E731
    actions = []
    if run.status in ("in_progress", "rework") and can("production:log"):
        actions.append("log")
    if run.status == "qc" and not pending and (led["qc"]["wip"] > 0 or led["outstanding_defects"] > 0) and can("quality:check"):
        actions.append("qc")
    if run.status == "qc" and pending and can("quality.decide"):
        actions.append("decide")
    decided_by = {u.id: u for u in db.scalars(select(User).where(User.id.in_([c.decided_by for c in db.scalars(select(QualityCheck).where(QualityCheck.run_id == run.id)) if c.decided_by] or [0])))}
    return {
        "id": run.id, "order_id": run.order_id, "customer_name": db.get(Customer, order.customer_id).name,
        "order_status": order.status, "status": run.status, "created_at": run.created_at,
        "ordered_qty": led["ordered_qty"], "stages": led["stages"] + [led["qc"]],
        "outstanding_defects": led["outstanding_defects"], "accepted_qty": led["accepted_qty"],
        "rejected_qty": led["rejected_qty"], "final_good": led["final_good"], "waste_rate": led["waste_rate"],
        "pending_decision": pending,
        "checks": [
            {"id": c.id, "result": c.result, "reason": c.reason, "decision": c.decision,
             "decided_by_name": _name(decided_by.get(c.decided_by)), "created_at": c.created_at}
            for c in checks
        ],
        "logs": [
            {"id": log.id, "step_code": step.code, "step_name": step.name, "good": log.good_qty, "defective": log.defective_qty,
             "scrap": log.scrap_qty, "operator_name": _name(op), "at": log.at}
            for log, step, op in logs
        ],
        "actions": actions,
    }


def list_runs(db: Session, *, status: str | None, order_id: int | None, limit: int, offset: int) -> tuple[list[dict], int]:
    conditions = []
    if status:
        conditions.append(ProductionRun.status == status)
    if order_id is not None:
        conditions.append(ProductionRun.order_id == order_id)
    total = db.scalar(select(func.count()).select_from(ProductionRun).where(*conditions)) or 0
    rows = db.execute(
        select(ProductionRun, Order, Customer.name).join(Order, Order.id == ProductionRun.order_id)
        .join(Customer, Customer.id == Order.customer_id).where(*conditions)
        .order_by(ProductionRun.id.desc()).limit(limit).offset(offset)
    ).all()
    result = []
    for run, order, customer_name in rows:
        led = ledger(db, run)
        result.append({
            "id": run.id, "order_id": run.order_id, "customer_name": customer_name, "status": run.status,
            "ordered_qty": led["ordered_qty"], "final_good": led["final_good"],
            "waste_rate": led["waste_rate"], "created_at": run.created_at,
        })
    return result, total

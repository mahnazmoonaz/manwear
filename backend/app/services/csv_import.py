"""ورود دسته‌ای داده پایه از CSV: مواد اولیه، محصول/انواع، BOM، مشتریان، تأمین‌کنندگان.

قواعد:
- «همه یا هیچ»: اگر حتی یک ردیف خطا داشته باشد، هیچ‌چیز ثبت نمی‌شود و خطای هر ردیف گزارش می‌شود.
- فقط ایجاد؛ رکوردی که از قبل هست رد (skip) می‌شود و تغییر نمی‌کند.
- حالت dry_run فقط بررسی می‌کند و چیزی نمی‌نویسد.
- هر رکورد ساخته‌شده audit خودش را دارد و یک audit خلاصه (import.run) هم ثبت می‌شود.
"""
import csv
import io
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import _VALIDATION_MESSAGES, AppError
from app.core.text import normalize_digits
from app.models import BomItem, Customer, Material, MaterialMove, Product, ProductVariant, Supplier, User
from app.schemas.catalog import (
    Color, LongText, MaterialCreate, Name, PartyCreate, QtyPerUnit, Size, Sku, WastePercent,
)
from app.services import audit, inventory

MAX_ROWS = 2000
MAX_BYTES = 1_000_000

# (نام ستون، الزامی؟، توضیح فارسی، نام‌های فارسی پذیرفته‌شده)
COLUMNS: dict[str, list[tuple[str, bool, str, tuple[str, ...]]]] = {
    "materials": [
        ("name", True, "نام ماده، مثلاً «پارچه فاستونی»", ("نام", "نام ماده")),
        ("unit", True, "واحد، مثلاً متر، عدد، کیلوگرم", ("واحد",)),
        ("min_stock", False, "حداقل موجودی برای هشدار (پیش‌فرض ۰)", ("حداقل موجودی",)),
    ],
    "products": [
        ("product_name", True, "نام محصول، مثلاً «کت تک»", ("نام محصول", "محصول")),
        ("size", True, "سایز، مثلاً 52", ("سایز",)),
        ("color", True, "رنگ، مثلاً مشکی", ("رنگ",)),
        ("sku", True, "کد یکتای این نوع (هر sku فقط یک‌بار)", ("کد", "کد کالا")),
        ("description", False, "توضیح محصول (اختیاری)", ("توضیح", "توضیحات")),
    ],
    "bom": [
        ("product_name", True, "نام محصول (باید قبلاً ثبت شده باشد)", ("نام محصول", "محصول")),
        ("material_name", True, "نام ماده (باید قبلاً ثبت شده باشد)", ("نام ماده", "ماده")),
        ("qty_per_unit", True, "مصرف ماده برای هر یک واحد محصول (بزرگ‌تر از صفر)", ("مصرف هر واحد", "مقدار")),
        ("waste_percent", False, "درصد ضایعات ۰ تا ۱۰۰ (پیش‌فرض ۰)", ("درصد ضایعات", "ضایعات")),
    ],
    "opening_stock": [
        ("material_name", True, "نام ماده (باید قبلاً ثبت شده باشد)", ("نام ماده", "ماده")),
        ("qty", True, "موجودی فعلی در انبار (بزرگ‌تر از صفر)", ("مقدار", "موجودی")),
        ("unit_cost", True, "قیمت هر واحد به ریال (عدد صحیح)؛ برای میانگین موزون بهای مواد", ("قیمت واحد", "قیمت هر واحد")),
    ],
    "customers": [
        ("name", True, "نام مشتری", ("نام",)),
        ("phone", False, "تلفن", ("تلفن", "موبایل")),
        ("address", False, "نشانی", ("نشانی", "آدرس")),
    ],
    "suppliers": [
        ("name", True, "نام تأمین‌کننده", ("نام",)),
        ("phone", False, "تلفن", ("تلفن", "موبایل")),
        ("address", False, "نشانی", ("نشانی", "آدرس")),
    ],
}
KIND_PERMISSION = {
    "materials": "material:write", "products": "product:write", "bom": "product:write",
    "customers": "customer:write", "suppliers": "supplier:write", "opening_stock": "stock:receipt",
}
_NUMERIC = {"min_stock", "qty_per_unit", "waste_percent", "sku", "phone", "size", "qty", "unit_cost"}
OPENING_REF = "opening_balance"


def template_csv(kind: str) -> str:
    return ",".join(c[0] for c in COLUMNS[kind]) + "\r\n"


def _key(text: str) -> str:
    return " ".join(text.split()).casefold()


def _clean(col: str, value: str) -> str:
    value = value.strip()
    if col in _NUMERIC:
        value = normalize_digits(value).replace("٫", ".").replace("٬", "")
    return value


class _Err(Exception):
    pass


class _Report:
    def __init__(self) -> None:
        self.created = 0
        self.skipped = 0
        self.errors: list[dict] = []
        self.skipped_rows: list[dict] = []

    def error(self, row: int, message: str) -> None:
        self.errors.append({"row": row, "message": message})


class _Writer:
    def __init__(self, db: Session, actor: User, ip: str | None, enabled: bool) -> None:
        self.db, self.actor, self.ip, self.enabled = db, actor, ip, enabled

    def add(self, entity: str, obj):
        if not self.enabled:
            return obj
        obj.created_by = self.actor.id
        self.db.add(obj)
        self.db.flush()
        audit.record(self.db, user_id=self.actor.id, action=f"{entity}.create", entity=entity, entity_id=obj.id,
                     before=None, after=audit.snapshot(obj), ip=self.ip)
        return obj


def _validate(model: type[BaseModel], data: dict) -> BaseModel:
    try:
        return model(**data)
    except ValidationError as exc:
        parts = []
        for err in exc.errors():
            field = ".".join(str(x) for x in err["loc"])
            msg = err.get("ctx", {}).get("error")
            parts.append(f"ستون «{field}»: " + (str(msg) if msg else _VALIDATION_MESSAGES.get(err["type"], "مقدار نامعتبر است.")))
        raise _Err("؛ ".join(parts)) from None


# ---------- خواندن CSV ----------

def parse_csv(kind: str, text: str) -> list[tuple[int, dict[str, str]]]:
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise AppError(422, "csv_too_large", "فایل بیش از حد بزرگ است (حداکثر ۱ مگابایت).")
    text = text.lstrip("\ufeff")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise AppError(422, "csv_empty", "فایل خالی است.")
    delimiter = max((",", ";", "\t"), key=lambda d: lines[0].count(d))
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=delimiter)
    header = [h.strip().lstrip("\ufeff") for h in next(reader)]
    alias = {a: name for name, _, _, aliases in COLUMNS[kind] for a in (*aliases, name)}
    cols = [alias.get(h) for h in header]
    required = [name for name, req, _, _ in COLUMNS[kind] if req]
    missing = [c for c in required if c not in cols]
    if missing:
        raise AppError(422, "csv_missing_columns", "ستون‌های الزامی در فایل نیست: " + "، ".join(missing))
    if len({c for c in cols if c}) != len([c for c in cols if c]):
        raise AppError(422, "csv_duplicate_columns", "یک ستون بیش از یک‌بار در سطر اول آمده است.")
    rows = []
    for i, raw in enumerate(reader, start=2):
        if not any(cell.strip() for cell in raw):
            continue
        rows.append((i, {c: _clean(c, raw[j]) if j < len(raw) else "" for j, c in enumerate(cols) if c}))
    if not rows:
        raise AppError(422, "csv_empty", "فایل فقط سطر عنوان دارد و ردیف داده‌ای ندارد.")
    if len(rows) > MAX_ROWS:
        raise AppError(422, "csv_too_many_rows", f"حداکثر {MAX_ROWS} ردیف در هر فایل مجاز است.")
    return rows


# ---------- هر نوع ----------

def _materials(db, rows, w, rep):
    existing = {_key(n) for n in db.scalars(select(Material.name))}
    seen: dict[str, int] = {}
    for row, data in rows:
        try:
            ok = _validate(MaterialCreate, {k: v for k, v in {"name": data.get("name", ""), "unit": data.get("unit", ""), "min_stock": data.get("min_stock") or None}.items() if v is not None})
            k = _key(ok.name)
            if k in seen:
                raise _Err(f"نام تکراری در فایل (قبلاً در ردیف {seen[k]} آمده است).")
            seen[k] = row
            if k in existing:
                rep.skipped += 1
                rep.skipped_rows.append({"row": row, "message": f"«{ok.name}» از قبل ثبت شده است."})
                continue
            w.add("material", Material(name=ok.name, unit=ok.unit, min_stock=ok.min_stock))
            rep.created += 1
        except _Err as e:
            rep.error(row, str(e))


def _parties(model, entity):
    def run(db, rows, w, rep):
        existing = {_key(n) for n in db.scalars(select(model.name))}
        seen: dict[str, int] = {}
        for row, data in rows:
            try:
                ok = _validate(PartyCreate, {"name": data.get("name", ""), "phone": data.get("phone") or None, "address": data.get("address") or None})
                k = _key(ok.name)
                if k in seen:
                    raise _Err(f"نام تکراری در فایل (قبلاً در ردیف {seen[k]} آمده است).")
                seen[k] = row
                if k in existing:
                    rep.skipped += 1
                    rep.skipped_rows.append({"row": row, "message": f"«{ok.name}» از قبل ثبت شده است."})
                    continue
                w.add(entity, model(name=ok.name, phone=ok.phone, address=ok.address))
                rep.created += 1
            except _Err as e:
                rep.error(row, str(e))
    return run


class _ProductRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    product_name: Name
    description: LongText | None = None
    size: Size
    color: Color
    sku: Sku


def _products(db, rows, w, rep):
    products = {_key(p.name): p for p in db.scalars(select(Product))}
    variants_by_sku = {v.sku: v for v in db.scalars(select(ProductVariant))}
    combos = {(v.product_id, v.size, v.color) for v in variants_by_sku.values()}
    new_products: dict[str, Product] = {}
    sku_rows: dict[str, int] = {}
    combo_rows: dict[tuple, int] = {}
    for row, data in rows:
        try:
            ok = _validate(_ProductRow, {
                "product_name": data.get("product_name", ""), "size": data.get("size", ""), "color": data.get("color", ""),
                "sku": data.get("sku", ""), "description": data.get("description") or None,
            })
            pkey = _key(ok.product_name)
            product = products.get(pkey) or new_products.get(pkey)
            if product is not None and getattr(product, "is_active", True) is False:
                raise _Err(f"محصول «{ok.product_name}» غیرفعال است.")
            if ok.sku in sku_rows:
                raise _Err(f"sku تکراری در فایل (قبلاً در ردیف {sku_rows[ok.sku]} آمده است).")
            pid = product.id if product is not None and product.id is not None else ("new", pkey)
            combo = (pid, ok.size, ok.color)
            if combo in combo_rows:
                raise _Err(f"ترکیب سایز و رنگ برای این محصول تکراری است (ردیف {combo_rows[combo]}).")
            existing = variants_by_sku.get(ok.sku)
            if existing is not None:
                if (existing.product_id, existing.size, existing.color) == combo:
                    sku_rows[ok.sku] = combo_rows[combo] = row
                    rep.skipped += 1
                    rep.skipped_rows.append({"row": row, "message": f"sku «{ok.sku}» از قبل ثبت شده است."})
                    continue
                raise _Err(f"sku «{ok.sku}» قبلاً برای نوع دیگری ثبت شده است.")
            if combo in combos:
                raise _Err("این ترکیب سایز و رنگ برای این محصول قبلاً ثبت شده است.")
            if product is None:
                product = w.add("product", Product(name=ok.product_name, description=ok.description))
                new_products[pkey] = product
            sku_rows[ok.sku] = combo_rows[combo] = row
            w.add("product_variant", ProductVariant(product_id=product.id, size=ok.size, color=ok.color, sku=ok.sku))
            rep.created += 1
        except _Err as e:
            rep.error(row, str(e))


class _BomRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qty_per_unit: QtyPerUnit
    waste_percent: WastePercent = Decimal("0")


def _bom(db, rows, w, rep):
    products = {_key(p.name): p for p in db.scalars(select(Product))}
    materials = {_key(m.name): m for m in db.scalars(select(Material))}
    pairs = {(b.product_id, b.material_id) for b in db.scalars(select(BomItem))}
    seen: dict[tuple, int] = {}
    for row, data in rows:
        try:
            product = products.get(_key(data.get("product_name", "")))
            material = materials.get(_key(data.get("material_name", "")))
            if product is None:
                raise _Err(f"محصول «{data.get('product_name', '')}» پیدا نشد (اول محصولات را وارد کنید).")
            if not product.is_active:
                raise _Err(f"محصول «{product.name}» غیرفعال است.")
            if material is None:
                raise _Err(f"ماده «{data.get('material_name', '')}» پیدا نشد (اول مواد اولیه را وارد کنید).")
            if not material.is_active:
                raise _Err(f"ماده «{material.name}» غیرفعال است.")
            ok = _validate(_BomRow, {k: v for k, v in {"qty_per_unit": data.get("qty_per_unit", ""), "waste_percent": data.get("waste_percent") or None}.items() if v is not None})
            pair = (product.id, material.id)
            if pair in seen:
                raise _Err(f"این ماده برای این محصول قبلاً در ردیف {seen[pair]} آمده است.")
            seen[pair] = row
            if pair in pairs:
                rep.skipped += 1
                rep.skipped_rows.append({"row": row, "message": f"«{material.name}» در BOM «{product.name}» از قبل هست (بدون تغییر)."})
                continue
            w.add("bom_item", BomItem(product_id=product.id, material_id=material.id, qty_per_unit=ok.qty_per_unit, waste_percent=ok.waste_percent))
            rep.created += 1
        except _Err as e:
            rep.error(row, str(e))


class _OpeningRow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    qty: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=3)]
    unit_cost: Annotated[int, Field(gt=0, le=10**13)]


def _opening_stock(db, rows, w, rep):
    """موجودی اول دوره = یک رسید با ref_type=opening_balance. فقط برای مواد بدون هیچ حرکتی (جلوگیری از دوبار شمردن)."""
    materials = {_key(m.name): m for m in db.scalars(select(Material))}
    has_moves = set(db.scalars(select(MaterialMove.material_id).distinct()))
    seen: dict[int, int] = {}
    for row, data in rows:
        try:
            material = materials.get(_key(data.get("material_name", "")))
            if material is None:
                raise _Err(f"ماده «{data.get('material_name', '')}» پیدا نشد (اول مواد اولیه را وارد کنید).")
            if not material.is_active:
                raise _Err(f"ماده «{material.name}» غیرفعال است.")
            ok = _validate(_OpeningRow, {"qty": data.get("qty", ""), "unit_cost": data.get("unit_cost", "")})
            if material.id in seen:
                raise _Err(f"این ماده قبلاً در ردیف {seen[material.id]} آمده است.")
            seen[material.id] = row
            if material.id in has_moves:
                rep.skipped += 1
                rep.skipped_rows.append({"row": row, "message": f"برای «{material.name}» قبلاً حرکت انبار ثبت شده؛ موجودی اول دوره فقط برای مواد بدون حرکت است."})
                continue
            if w.enabled:
                inventory.receipt(w.db, w.actor, w.ip, material.id, ok.qty, ok.unit_cost, ref_type=OPENING_REF, commit=False)
            rep.created += 1
        except _Err as e:
            rep.error(row, str(e))


_RUNNERS = {
    "materials": _materials, "products": _products, "bom": _bom, "opening_stock": _opening_stock,
    "customers": _parties(Customer, "customer"), "suppliers": _parties(Supplier, "supplier"),
}


def run_import(db: Session, actor: User, ip: str | None, kind: str, text: str, dry_run: bool) -> dict:
    if kind not in _RUNNERS:
        raise AppError(404, "unknown_import_kind", "نوع داده برای ورود پیدا نشد.")
    rows = parse_csv(kind, text)
    # گذر اول: فقط بررسی (چیزی نوشته نمی‌شود)
    check = _Report()
    _RUNNERS[kind](db, rows, _Writer(db, actor, ip, False), check)
    result = {
        "kind": kind, "dry_run": dry_run, "total_rows": len(rows), "created": check.created, "skipped": check.skipped,
        "errors": check.errors, "skipped_rows": check.skipped_rows[:50], "applied": False,
    }
    if check.errors or dry_run or check.created == 0:
        return result
    # گذر دوم: ثبت واقعی در یک تراکنش
    rep = _Report()
    try:
        _RUNNERS[kind](db, rows, _Writer(db, actor, ip, True), rep)
        if rep.errors:  # نباید پیش بیاید؛ اگر آمد هیچ‌چیز ثبت نشود
            raise RuntimeError("import validation drift")
        audit.record(db, user_id=actor.id, action="import.run", entity="import", entity_id=None, before=None,
                     after={"kind": kind, "rows": len(rows), "created": rep.created, "skipped": rep.skipped}, ip=ip)
        db.commit()
    except Exception:
        db.rollback()
        raise
    result.update(created=rep.created, skipped=rep.skipped, applied=True)
    return result

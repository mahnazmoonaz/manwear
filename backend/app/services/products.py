"""محصول، انواع محصول (سایز/رنگ/sku) و BOM.

قواعد: sku یکتاست؛ ترکیب (سایز، رنگ) در هر محصول یکتاست؛ هر ماده در BOM یک محصول فقط یک‌بار می‌آید.
محصول/تنوع/ماده با غیرفعال‌سازی «حذف» می‌شوند؛ ردیف BOM تعریف است نه رکورد مالی/موجودی،
پس قابل حذف است و before آن در audit_log می‌ماند.
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.models import BomItem, Material, Product, ProductVariant
from app.services import audit
from app.services._crud import CrudService, apply_update, create_record, require_not_null

service = CrudService(
    model=Product, entity="product", not_found_code="product_not_found",
    not_found_message="محصول پیدا نشد.", search_columns=(Product.name,),
)


def _active_product(db: Session, product_id: int) -> Product:
    product = service.get(db, product_id)
    if not product.is_active:
        raise AppError(409, "product_inactive", "این محصول غیرفعال است.")
    return product


# ---------- انواع محصول ----------

def _variant(db: Session, product_id: int, variant_id: int) -> ProductVariant:
    variant = db.get(ProductVariant, variant_id)
    if variant is None or variant.product_id != product_id:
        raise AppError(404, "variant_not_found", "نوع محصول پیدا نشد.")
    return variant


def _check_variant_unique(db: Session, product_id: int, size: str, color: str, sku: str, exclude_id: int | None):
    sku_owner = db.scalar(select(ProductVariant.id).where(ProductVariant.sku == sku))
    if sku_owner is not None and sku_owner != exclude_id:
        raise AppError(409, "sku_taken", "این sku قبلاً برای نوع دیگری ثبت شده است.")
    combo_owner = db.scalar(
        select(ProductVariant.id).where(
            ProductVariant.product_id == product_id, ProductVariant.size == size, ProductVariant.color == color
        )
    )
    if combo_owner is not None and combo_owner != exclude_id:
        raise AppError(409, "variant_duplicate", "این ترکیب سایز و رنگ برای این محصول قبلاً ثبت شده است.")


def list_variants(db: Session, product_id: int, is_active: bool | None = None) -> list[ProductVariant]:
    service.get(db, product_id)
    conditions = [ProductVariant.product_id == product_id]
    if is_active is not None:
        conditions.append(ProductVariant.is_active.is_(is_active))
    return list(db.scalars(select(ProductVariant).where(*conditions).order_by(ProductVariant.id)))


def create_variant(db: Session, actor, ip: str | None, product_id: int, data: dict) -> ProductVariant:
    _active_product(db, product_id)
    _check_variant_unique(db, product_id, data["size"], data["color"], data["sku"], None)
    return create_record(db, actor, ip, "product_variant", ProductVariant(product_id=product_id, **data))


def update_variant(
    db: Session, actor, ip: str | None, product_id: int, variant_id: int, changes: dict,
    action: str | None = None,
) -> ProductVariant:
    variant = _variant(db, product_id, variant_id)
    require_not_null(changes, ("size", "color", "sku", "is_active"))

    def checks(obj: ProductVariant, ch: dict) -> None:
        _check_variant_unique(
            db, product_id, ch.get("size", obj.size), ch.get("color", obj.color),
            ch.get("sku", obj.sku), obj.id,
        )

    return apply_update(db, actor, ip, "product_variant", variant, changes, action, extra_checks=checks)


def deactivate_variant(db: Session, actor, ip: str | None, product_id: int, variant_id: int) -> ProductVariant:
    return update_variant(
        db, actor, ip, product_id, variant_id, {"is_active": False}, action="product_variant.deactivate"
    )


# ---------- BOM ----------

def _bom_view(item: BomItem, material: Material) -> dict:
    return {
        "id": item.id,
        "product_id": item.product_id,
        "material_id": item.material_id,
        "material_name": material.name,
        "material_unit": material.unit,
        "material_is_active": material.is_active,
        "qty_per_unit": item.qty_per_unit,
        "waste_percent": item.waste_percent,
    }


def _bom_item(db: Session, product_id: int, item_id: int) -> BomItem:
    item = db.get(BomItem, item_id)
    if item is None or item.product_id != product_id:
        raise AppError(404, "bom_item_not_found", "ردیف BOM پیدا نشد.")
    return item


def list_bom(db: Session, product_id: int) -> list[dict]:
    service.get(db, product_id)
    rows = db.execute(
        select(BomItem, Material)
        .join(Material, Material.id == BomItem.material_id)
        .where(BomItem.product_id == product_id)
        .order_by(BomItem.id)
    ).all()
    return [_bom_view(item, material) for item, material in rows]


def add_bom_item(db: Session, actor, ip: str | None, product_id: int, data: dict) -> dict:
    _active_product(db, product_id)
    material = db.get(Material, data["material_id"])
    if material is None:
        raise AppError(422, "material_not_found", "ماده انتخاب‌شده وجود ندارد.")
    if not material.is_active:
        raise AppError(422, "material_inactive", "ماده انتخاب‌شده غیرفعال است.")
    if db.scalar(
        select(BomItem.id).where(BomItem.product_id == product_id, BomItem.material_id == material.id)
    ):
        raise AppError(409, "bom_duplicate_material", "این ماده قبلاً در BOM این محصول ثبت شده است.")
    item = create_record(db, actor, ip, "bom_item", BomItem(product_id=product_id, **data))
    return _bom_view(item, material)


def update_bom_item(db: Session, actor, ip: str | None, product_id: int, item_id: int, changes: dict) -> dict:
    item = _bom_item(db, product_id, item_id)
    require_not_null(changes, ("qty_per_unit", "waste_percent"))
    apply_update(db, actor, ip, "bom_item", item, changes)
    return _bom_view(item, db.get(Material, item.material_id))


def remove_bom_item(db: Session, actor, ip: str | None, product_id: int, item_id: int) -> None:
    item = _bom_item(db, product_id, item_id)
    before = audit.snapshot(item)
    db.delete(item)
    db.flush()
    audit.record(
        db, user_id=actor.id, action="bom_item.delete", entity="bom_item", entity_id=item_id,
        before=before, after=None, ip=ip,
    )
    db.commit()

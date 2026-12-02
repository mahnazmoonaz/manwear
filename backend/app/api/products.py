from fastapi import Depends, Response
from sqlalchemy.orm import Session

from app.api._crud_router import make_crud_router
from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.catalog import (
    BomCreate, BomItemOut, BomUpdate, ProductCreate, ProductOut, ProductUpdate,
    VariantCreate, VariantOut, VariantUpdate,
)
from app.services import products as products_service

router = make_crud_router(
    prefix="/products", tag="products", service=products_service.service,
    read_perm="product:read", write_perm="product:write",
    create_schema=ProductCreate, update_schema=ProductUpdate, out_schema=ProductOut,
)

can_read = require_permission("product:read")
can_write = require_permission("product:write")


# ---------- انواع محصول ----------

@router.get("/{product_id}/variants", response_model=list[VariantOut])
def list_variants(product_id: int, is_active: bool | None = None, _: User = Depends(can_read), db: Session = Depends(get_db)):
    return products_service.list_variants(db, product_id, is_active)


@router.post("/{product_id}/variants", response_model=VariantOut, status_code=201)
def create_variant(
    product_id: int, body: VariantCreate, actor: User = Depends(can_write),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return products_service.create_variant(db, actor, ip, product_id, body.model_dump())


@router.patch("/{product_id}/variants/{variant_id}", response_model=VariantOut)
def update_variant(
    product_id: int, variant_id: int, body: VariantUpdate, actor: User = Depends(can_write),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return products_service.update_variant(db, actor, ip, product_id, variant_id, body.model_dump(exclude_unset=True))


@router.delete("/{product_id}/variants/{variant_id}", response_model=VariantOut)
def deactivate_variant(
    product_id: int, variant_id: int, actor: User = Depends(can_write),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    """حذف نرم: نوع محصول غیرفعال می‌شود."""
    return products_service.deactivate_variant(db, actor, ip, product_id, variant_id)


# ---------- BOM ----------

@router.get("/{product_id}/bom", response_model=list[BomItemOut])
def list_bom(product_id: int, _: User = Depends(can_read), db: Session = Depends(get_db)):
    return products_service.list_bom(db, product_id)


@router.post("/{product_id}/bom", response_model=BomItemOut, status_code=201)
def add_bom_item(
    product_id: int, body: BomCreate, actor: User = Depends(can_write),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return products_service.add_bom_item(db, actor, ip, product_id, body.model_dump())


@router.patch("/{product_id}/bom/{item_id}", response_model=BomItemOut)
def update_bom_item(
    product_id: int, item_id: int, body: BomUpdate, actor: User = Depends(can_write),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    return products_service.update_bom_item(db, actor, ip, product_id, item_id, body.model_dump(exclude_unset=True))


@router.delete("/{product_id}/bom/{item_id}", status_code=204)
def remove_bom_item(
    product_id: int, item_id: int, actor: User = Depends(can_write),
    db: Session = Depends(get_db), ip: str | None = Depends(client_ip),
):
    products_service.remove_bom_item(db, actor, ip, product_id, item_id)
    return Response(status_code=204)

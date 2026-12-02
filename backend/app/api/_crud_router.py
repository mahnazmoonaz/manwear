"""سازندهٔ router برای موجودیت‌های پایه؛ فقط سرویس را صدا می‌زند و مجوز را اعمال می‌کند."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.catalog import Page


def make_crud_router(*, prefix: str, tag: str, service, read_perm: str, write_perm: str,
                     create_schema, update_schema, out_schema) -> APIRouter:
    router = APIRouter(prefix=prefix, tags=[tag])
    can_read = require_permission(read_perm)
    can_write = require_permission(write_perm)

    @router.get("", response_model=Page[out_schema])
    def list_items(
        q: str | None = Query(default=None, max_length=100, description="جستجو در نام (و تلفن)"),
        is_active: bool | None = None,
        limit: int = Query(default=20, ge=1, le=200),
        offset: int = Query(default=0, ge=0),
        _: User = Depends(can_read),
        db: Session = Depends(get_db),
    ):
        items, total = service.list(db, q=q, is_active=is_active, limit=limit, offset=offset)
        return {"items": items, "total": total, "limit": limit, "offset": offset}

    @router.post("", response_model=out_schema, status_code=201)
    def create_item(
        body: create_schema,
        actor: User = Depends(can_write),
        db: Session = Depends(get_db),
        ip: str | None = Depends(client_ip),
    ):
        return service.create(db, actor, ip, body.model_dump())

    @router.get("/{item_id}", response_model=out_schema)
    def get_item(item_id: int, _: User = Depends(can_read), db: Session = Depends(get_db)):
        return service.get(db, item_id)

    @router.patch("/{item_id}", response_model=out_schema)
    def update_item(
        item_id: int,
        body: update_schema,
        actor: User = Depends(can_write),
        db: Session = Depends(get_db),
        ip: str | None = Depends(client_ip),
    ):
        return service.update(db, actor, ip, item_id, body.model_dump(exclude_unset=True))

    @router.delete("/{item_id}", response_model=out_schema)
    def deactivate_item(
        item_id: int,
        actor: User = Depends(can_write),
        db: Session = Depends(get_db),
        ip: str | None = Depends(client_ip),
    ):
        """حذف نرم: رکورد غیرفعال می‌شود، پاک نمی‌شود."""
        return service.deactivate(db, actor, ip, item_id)

    return router

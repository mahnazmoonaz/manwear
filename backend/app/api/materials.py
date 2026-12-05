from fastapi import Depends, Query
from sqlalchemy.orm import Session

from app.api._crud_router import make_crud_router
from app.core.deps import get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.inventory import MovePage
from app.services import inventory
from app.schemas.catalog import MaterialCreate, MaterialOut, MaterialUpdate
from app.services import materials as materials_service

router = make_crud_router(
    prefix="/materials", tag="materials", service=materials_service.service,
    read_perm="material:read", write_perm="material:write",
    create_schema=MaterialCreate, update_schema=MaterialUpdate, out_schema=MaterialOut,
)


@router.get("/{material_id}/moves", response_model=MovePage)
def material_moves(
    material_id: int,
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    _: User = Depends(require_permission("stock:read")),
    db: Session = Depends(get_db),
):
    """دفتر حرکات یک ماده (جدیدترین اول) همراه با موجودی بعد از هر حرکت."""
    items, total = inventory.list_moves(db, material_id, limit=limit, offset=offset)
    return {"items": items, "total": total, "limit": limit, "offset": offset}

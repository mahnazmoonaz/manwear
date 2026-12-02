from app.api._crud_router import make_crud_router
from app.schemas.catalog import MaterialCreate, MaterialOut, MaterialUpdate
from app.services import materials as materials_service

router = make_crud_router(
    prefix="/materials", tag="materials", service=materials_service.service,
    read_perm="material:read", write_perm="material:write",
    create_schema=MaterialCreate, update_schema=MaterialUpdate, out_schema=MaterialOut,
)

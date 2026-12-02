from app.api._crud_router import make_crud_router
from app.schemas.catalog import PartyCreate, PartyOut, PartyUpdate
from app.services import suppliers as suppliers_service

router = make_crud_router(
    prefix="/suppliers", tag="suppliers", service=suppliers_service.service,
    read_perm="supplier:read", write_perm="supplier:write",
    create_schema=PartyCreate, update_schema=PartyUpdate, out_schema=PartyOut,
)

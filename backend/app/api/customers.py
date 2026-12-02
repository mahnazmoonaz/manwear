from app.api._crud_router import make_crud_router
from app.schemas.catalog import PartyCreate, PartyOut, PartyUpdate
from app.services import customers as customers_service

router = make_crud_router(
    prefix="/customers", tag="customers", service=customers_service.service,
    read_perm="customer:read", write_perm="customer:write",
    create_schema=PartyCreate, update_schema=PartyUpdate, out_schema=PartyOut,
)

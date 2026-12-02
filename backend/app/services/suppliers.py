from app.models import Supplier
from app.services._crud import CrudService

service = CrudService(
    model=Supplier, entity="supplier", not_found_code="supplier_not_found",
    not_found_message="تأمین‌کننده پیدا نشد.", search_columns=(Supplier.name, Supplier.phone),
)

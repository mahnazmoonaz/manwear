from app.models import Customer
from app.services._crud import CrudService

service = CrudService(
    model=Customer, entity="customer", not_found_code="customer_not_found",
    not_found_message="مشتری پیدا نشد.", search_columns=(Customer.name, Customer.phone),
)

from app.models import Material
from app.services._crud import CrudService

service = CrudService(
    model=Material, entity="material", not_found_code="material_not_found",
    not_found_message="ماده اولیه پیدا نشد.", search_columns=(Material.name,),
    non_nullable=("name", "unit", "min_stock", "is_active"),
)

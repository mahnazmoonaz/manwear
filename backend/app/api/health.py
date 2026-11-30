from fastapi import APIRouter

from app.services import health as health_service

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    return health_service.get_health()

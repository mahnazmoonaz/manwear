from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import ai, audit, auth, costing, customers, dashboard, finance, csv_import, health, marketing, materials, orders, products, purchase_orders, purchase_requests, reports, roles, runs, stock, suppliers, users
from app.core.config import Settings, settings as default_settings
from app.core.errors import register_error_handlers
from app.core.security_headers import SecurityHeadersMiddleware
from app.jobs.scheduler import build_scheduler

ROUTERS = (health, auth, users, roles, audit, customers, suppliers, materials, products, orders, stock, purchase_requests, purchase_orders, runs, reports, dashboard, finance, costing, marketing, csv_import, ai)


def create_app(cfg: Settings = default_settings) -> FastAPI:
    if cfg.is_production:
        cfg.check_production_secrets()
    # در production مستندات تعاملی و schema عمومی نباشد
    docs = {"docs_url": None, "redoc_url": None, "openapi_url": None} if cfg.is_production else {}
    scheduler = build_scheduler(cfg)  # فقط با AI_ENABLED=true و کلید؛ وگرنه None

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if scheduler is not None:
            scheduler.start()
        yield
        if scheduler is not None:
            scheduler.shutdown(wait=False)

    application = FastAPI(title="manwear", version="0.1.0", lifespan=lifespan, **docs)
    application.state.scheduler = scheduler
    register_error_handlers(application)
    for module in ROUTERS:
        application.include_router(module.router, prefix="/api/v1")
    application.add_middleware(SecurityHeadersMiddleware)
    origins = cfg.cors_origin_list
    if origins:  # خالی = فقط همان origin؛ CORS اصلاً فعال نمی‌شود
        application.add_middleware(
            CORSMiddleware, allow_origins=origins, allow_credentials=False,
            allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"], allow_headers=["Authorization", "Content-Type"], max_age=600,
        )
    return application


app = create_app()

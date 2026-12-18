from fastapi import FastAPI

from app.api import audit, auth, costing, customers, dashboard, finance, finance_reports, health, materials, orders, products, purchase_orders, purchase_requests, reports, roles, runs, stock, suppliers, users
from app.core.errors import register_error_handlers

app = FastAPI(title="manwear", version="0.1.0")
register_error_handlers(app)

for module in (health, auth, users, roles, audit, customers, suppliers, materials, products, orders, stock, purchase_requests, purchase_orders, runs, reports, dashboard, finance, costing, finance_reports):
    app.include_router(module.router, prefix="/api/v1")

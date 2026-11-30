from fastapi import FastAPI

from app.api import audit, auth, health, roles, users
from app.core.errors import register_error_handlers

app = FastAPI(title="manwear", version="0.1.0")
register_error_handlers(app)

for module in (health, auth, users, roles, audit):
    app.include_router(module.router, prefix="/api/v1")

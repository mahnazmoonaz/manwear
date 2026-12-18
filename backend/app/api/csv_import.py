from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_current_user, get_db
from app.core.errors import AppError
from app.models import User
from app.schemas.csv_import import ImportIn, ImportOut, TemplateOut
from app.services import auth as auth_service
from app.services import csv_import as svc

router = APIRouter(prefix="/import", tags=["import"])


def import_user(kind: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
    """مجوز بر اساس نوع داده؛ نوع ناشناخته فقط برای کسی که مدیریت کاربران دارد 404 می‌دهد."""
    needed = svc.KIND_PERMISSION.get(kind, "user:manage")
    if not auth_service.has_permission(db, user, needed):
        raise AppError(403, "forbidden", "شما اجازه انجام این کار را ندارید.")
    if kind not in svc.KIND_PERMISSION:
        raise AppError(404, "unknown_import_kind", "نوع داده برای ورود پیدا نشد.")
    return user


@router.get("/{kind}/template", response_model=TemplateOut)
def template(kind: str, _: User = Depends(import_user)):
    return {
        "kind": kind, "csv": svc.template_csv(kind),
        "columns": [{"name": n, "required": r, "hint": h} for n, r, h, _a in svc.COLUMNS[kind]],
    }


@router.post("/{kind}", response_model=ImportOut)
def run(kind: str, body: ImportIn, actor: User = Depends(import_user), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """dry_run=true فقط بررسی می‌کند. ثبت واقعی فقط وقتی هیچ ردیفی خطا نداشته باشد انجام می‌شود."""
    return svc.run_import(db, actor, ip, kind, body.csv, body.dry_run)

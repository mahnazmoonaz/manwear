from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.api.reports import FORMATS, XLSX
from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.finance_reports import ClosePreview, FinanceReport, PeriodCreate, PeriodOut
from app.services import finance_reporting, periods, report_export

router = APIRouter(tags=["finance"])
can_report = require_permission("report:finance")
can_close = require_permission("finance.close_period")


def _respond(db: Session, date_from: date, date_to: date, fmt: str):
    rep = finance_reporting.report(db, date_from, date_to)
    if fmt == "json":
        return rep
    headers, rows = finance_reporting.table(rep)
    name = f"finance_{date_from.isoformat()}_{date_to.isoformat()}.{fmt}"
    if fmt == "csv":
        body, media = report_export.to_csv(headers, rows), "text/csv; charset=utf-8"
    else:
        body, media = report_export.to_xlsx("گزارش مالی", headers, rows), XLSX
    return Response(content=body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/finance/reports/summary", response_model=FinanceReport)
def finance_summary(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"), format: FORMATS = "json",
    _: User = Depends(can_report), db: Session = Depends(get_db),
):
    """گزارش مالی بازهٔ [from، to]: فروش، هزینه، سود، جریان نقدی و بدهی‌ها؛ format=json|csv|xlsx."""
    return _respond(db, date_from, date_to, format)


@router.get("/reports/finance", response_model=FinanceReport)
def finance_report_alias(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"), format: FORMATS = "json",
    _: User = Depends(can_report), db: Session = Depends(get_db),
):
    """همان گزارش مالی با مسیر خانوادهٔ /reports (spec بخش ۱۲)."""
    return _respond(db, date_from, date_to, format)


@router.get("/finance/periods", response_model=list[PeriodOut])
def list_periods(user: User = Depends(require_permission("finance:read")), db: Session = Depends(get_db)):
    return periods.list_periods(db, user)


@router.post("/finance/periods", response_model=PeriodOut, status_code=201)
def create_period(body: PeriodCreate, actor: User = Depends(can_close), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """ایجاد دورهٔ حسابداری باز (بدون هم‌پوشانی)."""
    return periods.create_period(db, actor, ip, body.start_date, body.end_date)


@router.get("/finance/periods/{period_id}/close-preview", response_model=ClosePreview)
def close_preview(period_id: int, user: User = Depends(can_close), db: Session = Depends(get_db)):
    """پیش‌نمایش اثر بستن: جمع‌های مالی دوره، شمار پیش‌نویس‌ها و موانع."""
    return periods.preview_close(db, user, period_id)


@router.post("/finance/periods/{period_id}/close", response_model=PeriodOut)
def close_period(period_id: int, actor: User = Depends(can_close), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """بستن دوره (برگشت‌ناپذیر): ثبت یا تغییر سند با تاریخ داخل دوره بعد از آن ممنوع است."""
    return periods.close_period(db, actor, ip, period_id)

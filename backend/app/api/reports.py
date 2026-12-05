from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.reporting import InventoryReport, ProductionReport, SalesReport
from app.services import report_export, reporting

router = APIRouter(prefix="/reports", tags=["reports"])

FORMATS = Literal["json", "csv", "xlsx"]
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _respond(kind: str, report: dict, fmt: str, date_from: date, date_to: date):
    if fmt == "json":
        return report
    headers, rows = report_export.table(kind, report)
    filename = f"{kind}_{date_from.isoformat()}_{date_to.isoformat()}.{fmt}"
    if fmt == "csv":
        body, media = report_export.to_csv(headers, rows), "text/csv; charset=utf-8"
    else:
        body, media = report_export.to_xlsx(report_export.TITLES[kind], headers, rows), XLSX
    return Response(content=body, media_type=media, headers={"Content-Disposition": f'attachment; filename="{filename}"'})


@router.get("/sales", response_model=SalesReport)
def sales(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"), format: FORMATS = "json",
    _: User = Depends(require_permission("report:sales")), db: Session = Depends(get_db),
):
    """گزارش فروش بازه [from، to] (تاریخ میلادی ISO، روزهای کامل به وقت ایران)؛ format=json|csv|xlsx."""
    return _respond("sales", reporting.sales_report(db, date_from, date_to), format, date_from, date_to)


@router.get("/production", response_model=ProductionReport)
def production(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"), format: FORMATS = "json",
    _: User = Depends(require_permission("report:production")), db: Session = Depends(get_db),
):
    return _respond("production", reporting.production_report(db, date_from, date_to), format, date_from, date_to)


@router.get("/inventory", response_model=InventoryReport)
def inventory(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"), format: FORMATS = "json",
    _: User = Depends(require_permission("report:inventory")), db: Session = Depends(get_db),
):
    return _respond("inventory", reporting.inventory_report(db, date_from, date_to), format, date_from, date_to)

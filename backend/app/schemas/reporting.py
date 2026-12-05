from datetime import date
from typing import Annotated

from pydantic import BaseModel, Field

from app.schemas.catalog import Num

Level = Annotated[str, Field(pattern="^(danger|warning|info)$")]


class SalesSummary(BaseModel):
    orders_count: int
    delivered_qty: int
    sales_amount: int
    received_amount: int


class SalesRow(BaseModel):
    order_id: int
    customer_name: str
    delivered_date: str
    delivered_date_jalali: str
    qty: int
    amount: int


class ProductSalesRow(BaseModel):
    product_name: str
    qty: int
    amount: int


class SalesReport(BaseModel):
    date_from: date
    date_to: date
    summary: SalesSummary
    rows: list[SalesRow]
    by_product: list[ProductSalesRow]


class ProductionSummary(BaseModel):
    runs_started: int
    completed_runs: int
    finished_goods: int
    qc_pass: int
    qc_fail: int
    processed: int
    defective: int
    scrap: int
    waste_rate: float | None


class StepRow(BaseModel):
    code: str
    name: str
    good: int
    defective: int
    scrap: int
    processed: int
    waste_rate: float | None


class ProductionReport(BaseModel):
    date_from: date
    date_to: date
    summary: ProductionSummary
    rows: list[StepRow]


class InventorySummary(BaseModel):
    materials_count: int
    below_min_count: int
    receipts_value: int


class InventoryRow(BaseModel):
    material_id: int
    name: str
    unit: str
    opening: Num
    receipts: Num
    issues: Num
    returns: Num
    adjustments: Num
    closing: Num
    min_stock: Num
    below_min: bool
    receipts_value: int


class InventoryReport(BaseModel):
    date_from: date
    date_to: date
    summary: InventorySummary
    rows: list[InventoryRow]


class AlertItem(BaseModel):
    label: str
    path: str


class Alert(BaseModel):
    code: str
    level: Level
    title: str
    count: int
    items: list[AlertItem]


class DashboardMonth(BaseModel):
    from_: date = Field(alias="from")
    to: date
    label: str

    model_config = {"populate_by_name": True}


class DashboardCards(BaseModel):
    open_orders: int
    in_production: int
    low_stock: int | None
    month_sales: int | None
    month_orders: int | None


class Dashboard(BaseModel):
    month: DashboardMonth
    cards: DashboardCards
    alerts: list[Alert]

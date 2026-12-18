from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import client_ip, get_db
from app.core.permissions import require_permission
from app.models import User
from app.schemas.marketing import (
    CampaignCreate, CampaignOut, CampaignPage, CampaignUpdate, LeadCreate, LeadOut, LeadPage, LeadStatusIn,
    LeadUpdate, QuoteConvertIn, QuoteConvertOut, QuoteCreate, QuoteDetail, QuotePage, QuoteUpdate, SalesAnalysis,
)
from app.services import marketing as svc

router = APIRouter(tags=["marketing"])
manage_leads = require_permission("lead:manage")
manage_quotes = require_permission("quote:manage")
manage_campaigns = require_permission("campaign:manage")
send_perm = require_permission("marketing.send")


# ---------- سرنخ ----------

@router.get("/leads", response_model=LeadPage)
def list_leads(
    status: str | None = None, q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=20, ge=1, le=200), offset: int = Query(default=0, ge=0),
    _: User = Depends(manage_leads), db: Session = Depends(get_db),
):
    return svc.list_leads(db, status=status, q=q, limit=limit, offset=offset)


@router.post("/leads", response_model=LeadOut, status_code=201)
def create_lead(body: LeadCreate, actor: User = Depends(manage_leads), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.create_lead(db, actor, ip, body.model_dump())


@router.get("/leads/{lead_id}", response_model=LeadOut)
def get_lead(lead_id: int, _: User = Depends(manage_leads), db: Session = Depends(get_db)):
    return svc.get_lead(db, lead_id)


@router.patch("/leads/{lead_id}", response_model=LeadOut)
def update_lead(lead_id: int, body: LeadUpdate, actor: User = Depends(manage_leads), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.update_lead(db, actor, ip, lead_id, body.model_dump(exclude_unset=True))


@router.post("/leads/{lead_id}/status", response_model=LeadOut)
def change_lead_status(lead_id: int, body: LeadStatusIn, actor: User = Depends(manage_leads), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """پیگیری سرنخ: انتقال وضعیت (تبدیل‌شده فقط با تبدیل پیش‌فاکتور به سفارش)."""
    return svc.change_lead_status(db, actor, ip, lead_id, body.status)


# ---------- پیش‌فاکتور ----------

@router.get("/quotes", response_model=QuotePage)
def list_quotes(
    status: str | None = None, lead_id: int | None = None, customer_id: int | None = None,
    limit: int = Query(default=20, ge=1, le=200), offset: int = Query(default=0, ge=0),
    _: User = Depends(manage_quotes), db: Session = Depends(get_db),
):
    return svc.list_quotes(db, status=status, lead_id=lead_id, customer_id=customer_id, limit=limit, offset=offset)


@router.post("/quotes", response_model=QuoteDetail, status_code=201)
def create_quote(body: QuoteCreate, actor: User = Depends(manage_quotes), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.create_quote(db, actor, ip, body.model_dump())


@router.get("/quotes/{quote_id}", response_model=QuoteDetail)
def get_quote(quote_id: int, user: User = Depends(manage_quotes), db: Session = Depends(get_db)):
    return svc.get_quote(db, user, quote_id)


@router.patch("/quotes/{quote_id}", response_model=QuoteDetail)
def update_quote(quote_id: int, body: QuoteUpdate, actor: User = Depends(manage_quotes), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.update_quote(db, actor, ip, quote_id, body.model_dump())


@router.post("/quotes/{quote_id}/send", response_model=QuoteDetail)
def send_quote(quote_id: int, actor: User = Depends(manage_quotes), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.change_quote_status(db, actor, ip, quote_id, "sent")


@router.post("/quotes/{quote_id}/accept", response_model=QuoteDetail)
def accept_quote(quote_id: int, actor: User = Depends(manage_quotes), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """ثبت تأیید مشتری."""
    return svc.change_quote_status(db, actor, ip, quote_id, "accepted")


@router.post("/quotes/{quote_id}/reject", response_model=QuoteDetail)
def reject_quote(quote_id: int, actor: User = Depends(manage_quotes), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.change_quote_status(db, actor, ip, quote_id, "rejected")


@router.post("/quotes/{quote_id}/convert", response_model=QuoteConvertOut)
def convert_quote(quote_id: int, body: QuoteConvertIn, actor: User = Depends(manage_quotes), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.convert_quote(db, actor, ip, quote_id, body.model_dump())


# ---------- کمپین ----------

@router.get("/campaigns", response_model=CampaignPage)
def list_campaigns(
    status: str | None = None, limit: int = Query(default=20, ge=1, le=200), offset: int = Query(default=0, ge=0),
    _: User = Depends(manage_campaigns), db: Session = Depends(get_db),
):
    return svc.list_campaigns(db, status=status, limit=limit, offset=offset)


@router.post("/campaigns", response_model=CampaignOut, status_code=201)
def create_campaign(body: CampaignCreate, actor: User = Depends(manage_campaigns), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.create_campaign(db, actor, ip, body.model_dump())


@router.get("/campaigns/{campaign_id}", response_model=CampaignOut)
def get_campaign(campaign_id: int, _: User = Depends(manage_campaigns), db: Session = Depends(get_db)):
    return svc.get_campaign(db, campaign_id)


@router.patch("/campaigns/{campaign_id}", response_model=CampaignOut)
def update_campaign(campaign_id: int, body: CampaignUpdate, actor: User = Depends(manage_campaigns), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.update_campaign(db, actor, ip, campaign_id, body.model_dump())


@router.post("/campaigns/{campaign_id}/approve", response_model=CampaignOut)
def approve_campaign(campaign_id: int, actor: User = Depends(send_perm), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    return svc.approve_campaign(db, actor, ip, campaign_id)


@router.post("/campaigns/{campaign_id}/send", response_model=CampaignOut)
def send_campaign(campaign_id: int, actor: User = Depends(send_perm), db: Session = Depends(get_db), ip: str | None = Depends(client_ip)):
    """فقط ثبت وضعیت «ارسال‌شده»؛ کانال ارسال پیاده‌سازی نشده است."""
    return svc.send_campaign(db, actor, ip, campaign_id)


# ---------- تحلیل فروش ----------

@router.get("/marketing/analysis", response_model=SalesAnalysis)
def sales_analysis(
    date_from: date = Query(alias="from"), date_to: date = Query(alias="to"),
    _: User = Depends(require_permission("report:sales")), db: Session = Depends(get_db),
):
    """پرفروش‌ترین محصولات، مشتریان تکراری (≥۲ سفارش تحویل‌شده) و قیف سرنخ در بازه."""
    return svc.sales_analysis(db, date_from, date_to)

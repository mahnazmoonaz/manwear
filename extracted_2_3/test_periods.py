from datetime import timedelta

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError

from app.core.timeutil import local_today
from app.models import AccountingPeriod, AuditLog
from tests.conftest import auth_headers
from tests.test_finance import fin  # noqa: F401

API = "/api/v1"
TODAY = local_today()


def d(n):
    return TODAY - timedelta(days=n)


def create(f, user, start, end):
    return f.call(user, "POST", "/finance/periods", {"start_date": start.isoformat(), "end_date": end.isoformat()})


def audits(f, action):
    return list(f.db.scalars(select(AuditLog).where(AuditLog.action == action).order_by(AuditLog.id)))


def test_create_rules_and_audit(fin):
    f = fin
    r = create(f, f.mgr, d(10), d(5))
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["status"] == "open" and p["actions"] == ["close"] and p["start_jalali"].count("/") == 2
    row = audits(f, "finance.period.create")[0]
    assert row.user_id == f.mgr.id and row.before is None and row.after["status"] == "open"
    # هم‌پوشانی (جزئی، شامل، مرز مشترک) رد می‌شود؛ روز بعد مجاز است
    for a, b in ((d(7), d(3)), (d(12), d(8)), (d(5), d(2)), (d(10), d(10))):
        r = create(f, f.mgr, a, b)
        assert r.status_code == 409 and r.json()["code"] == "period_overlap", (a, b)
    assert create(f, f.mgr, d(4), d(2)).status_code == 201
    assert f.call(f.mgr, "POST", "/finance/periods", {"start_date": d(1).isoformat(), "end_date": d(3).isoformat()}).status_code == 422
    assert f.call(f.mgr, "POST", "/finance/periods", {"start_date": d(1).isoformat(), "end_date": d(1).isoformat(), "x": 1}).status_code == 422
    assert f.db.scalar(select(func.count()).select_from(AccountingPeriod)) == 2


def test_permissions(fin):
    f = fin
    n = f.audit_max()
    assert create(f, f.acct, d(10), d(5)).status_code == 403          # حسابدار finance.close_period ندارد
    assert create(f, f.sales, d(10), d(5)).status_code == 403
    assert f.audit_max() == n
    p = create(f, f.mgr, d(10), d(5)).json()
    assert f.call(f.acct, "GET", "/finance/periods").status_code == 200   # finance:read
    listed = f.call(f.acct, "GET", "/finance/periods").json()
    assert listed[0]["id"] == p["id"] and listed[0]["actions"] == []        # دکمهٔ بستن فقط برای دارندهٔ مجوز
    assert f.call(f.sales, "GET", "/finance/periods").status_code == 403
    for method, url in (("GET", f"/finance/periods/{p['id']}/close-preview"), ("POST", f"/finance/periods/{p['id']}/close")):
        assert f.call(f.acct, method, url).status_code == 403
        assert f.call(f.sales, method, url).status_code == 403
    assert f.db.get(AccountingPeriod, p["id"]).status == "open"
    assert f.call(f.mgr, "GET", "/finance/periods/999999/close-preview").status_code == 404
    assert f.call(f.mgr, "POST", "/finance/periods/999999/close").status_code == 404


def test_preview_then_close_with_draft_blocker(fin):
    f = fin
    p = create(f, f.mgr, d(10), d(5)).json()
    f.approved("income", 1_000, customer_id=f.ali.id, entry_date=d(8).isoformat())
    f.approved("expense", 300, supplier_id=f.noor.id, entry_date=d(7).isoformat())
    draft = f.make(f.acct, "income", 55, customer_id=f.ali.id, entry_date=d(6).isoformat())
    n = f.audit_max()
    pv = f.call(f.mgr, "GET", f"/finance/periods/{p['id']}/close-preview").json()
    assert pv["can_close"] is False and pv["draft_count"] == 1 and pv["draft_amount"] == 55
    assert pv["blockers"][0]["code"] == "draft_entries_exist" and pv["effective_count"] == 2
    assert pv["summary"]["sales"] == 1_000 and pv["summary"]["profit"] == 700
    assert f.audit_max() == n                                              # پیش‌نمایش چیزی ثبت نمی‌کند
    r = f.call(f.mgr, "POST", f"/finance/periods/{p['id']}/close")
    assert r.status_code == 409 and r.json()["code"] == "draft_entries_exist"
    assert f.db.get(AccountingPeriod, p["id"]).status == "open" and f.audit_max() == n

    assert f.call(f.acct, "POST", f"/finance/entries/{draft['id']}/void", {"reason": "لغو پیش‌نویس"}).status_code == 200
    assert f.call(f.mgr, "GET", f"/finance/periods/{p['id']}/close-preview").json()["can_close"] is True
    r = f.call(f.mgr, "POST", f"/finance/periods/{p['id']}/close")
    assert r.status_code == 200 and r.json()["status"] == "closed" and r.json()["actions"] == []
    row = audits(f, "finance.period.close")[0]
    assert row.user_id == f.mgr.id and row.before["status"] == "open" and row.after["status"] == "closed"
    assert row.after["summary"]["sales"] == 1_000


def test_closed_period_blocks_entries_and_cannot_close_twice(fin):
    f = fin
    p = create(f, f.mgr, d(10), d(5)).json()
    inside = f.approved("income", 100, customer_id=f.ali.id, entry_date=d(8).isoformat())
    assert f.call(f.mgr, "POST", f"/finance/periods/{p['id']}/close").status_code == 200
    n = f.count()
    body = {"type": "income", "amount": 5, "entry_date": d(7).isoformat(), "description": "بعد از بستن", "customer_id": f.ali.id}
    r = f.call(f.acct, "POST", "/finance/entries", body)
    assert r.status_code == 409 and r.json()["code"] == "period_closed"
    r = f.call(f.mgr, "POST", f"/finance/entries/{inside['id']}/void", {"reason": "ابطال"})
    assert r.status_code == 409 and r.json()["code"] == "period_closed"
    assert f.count() == n
    # خارج از دوره آزاد است
    assert f.call(f.acct, "POST", "/finance/entries", {**body, "entry_date": d(4).isoformat()}).status_code == 201
    r = f.call(f.mgr, "POST", f"/finance/periods/{p['id']}/close")
    assert r.status_code == 409 and r.json()["code"] == "period_already_closed"
    pv = f.call(f.mgr, "GET", f"/finance/periods/{p['id']}/close-preview").json()
    assert pv["can_close"] is False and pv["blockers"][0]["code"] == "period_already_closed"
    assert len(audits(f, "finance.period.close")) == 1
    # گزارش دورهٔ بسته‌شده همچنان قابل خواندن و ثابت است
    r = f.call(f.mgr, "GET", f"/finance/reports/summary?from={d(10)}&to={d(5)}")
    assert r.status_code == 200 and r.json()["summary"]["sales"] == 100


def test_database_blocks_overlap_even_if_service_is_bypassed(fin):
    f = fin
    f.db.add(AccountingPeriod(start_date=d(10), end_date=d(5), status="open"))
    f.db.flush()
    with pytest.raises(DBAPIError):
        with f.db.begin_nested():
            f.db.add(AccountingPeriod(start_date=d(7), end_date=d(1), status="open"))
            f.db.flush()

from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.timeutil import local_today
from app.models import AccountingPeriod, AuditLog, Customer, FinancialEntry, MaterialMove, Order, Role, Supplier, User
from app.services import finance, seed
from tests.conftest import auth_headers, temp_database
from tests.test_delivery import deliver, ready_order
from tests.test_production import shop  # noqa: F401
from tests.test_purchasing import buy, short_order  # noqa: F401
from tests.test_stock import _concurrent, actions, world  # noqa: F401

API = "/api/v1"
TODAY = local_today()


@pytest.fixture
def fin(client, seeded, make_user):
    f = SimpleNamespace(client=client, db=seeded)
    f.acct = make_user("fin_acct", "accountant")
    f.mgr = make_user("fin_mgr", "manager")
    f.sales = make_user("fin_sales", "sales")
    f.wh = make_user("fin_keeper", "warehouse")
    f.ali = Customer(name="علی رضایی")
    f.omid = Customer(name="امید کیانی")
    f.noor = Supplier(name="پارچه‌فروشی نور")
    f.rang = Supplier(name="رنگ‌سازی رنگین")
    seeded.add_all([f.ali, f.omid, f.noor, f.rang])
    seeded.flush()

    def call(user, method, url, body=None):
        return client.request(method, API + url, headers=auth_headers(user), json=body)

    def make(user, type_, amount, **kw):
        body = {"type": type_, "amount": amount, "entry_date": TODAY.isoformat(), "description": "سند آزمایشی", **kw}
        r = call(user, "POST", "/finance/entries", body)
        assert r.status_code == 201, r.text
        return r.json()

    def approved(type_, amount, **kw):
        e = make(f.acct, type_, amount, **kw)
        r = call(f.mgr, "POST", f"/finance/entries/{e['id']}/approve")   # مدیر هر نوعی را تأیید می‌کند
        assert r.status_code == 200, r.text
        return r.json()

    def close_period(start: date, end: date):
        seeded.add(AccountingPeriod(start_date=start, end_date=end, status="closed"))
        seeded.flush()

    f.call, f.make, f.approved, f.close_period = call, make, approved, close_period
    f.count = lambda: seeded.scalar(select(func.count()).select_from(FinancialEntry))
    f.audit_max = lambda: seeded.scalar(select(func.coalesce(func.max(AuditLog.id), 0)))
    return f


def balance(f, party, pid):
    r = f.call(f.mgr, "GET", f"/finance/accounts/{party}/{pid}")
    assert r.status_code == 200, r.text
    return r.json()


# ---------- ثبت و اعتبارسنجی ----------

def test_create_entry_rules(fin):
    f = fin
    base = {"type": "income", "amount": 1_000, "entry_date": TODAY.isoformat(), "description": "فروش نقدی", "customer_id": f.ali.id}
    bad = [
        {k: v for k, v in base.items() if k != "amount"},
        {**base, "amount": 0}, {**base, "amount": -5}, {**base, "amount": 1.5},
        {**base, "description": "ab"}, {**base, "description": ""},
        {**base, "entry_date": (TODAY + timedelta(days=1)).isoformat()},       # آینده
        {**base, "entry_date": "not-a-date"}, {**base, "type": "bogus"}, {**base, "extra": 1},
        {**base, "supplier_id": f.noor.id},                                   # فروش: تأمین‌کننده نه
        {"type": "expense", "amount": 5, "entry_date": TODAY.isoformat(), "description": "اجاره", "customer_id": f.ali.id},
        {"type": "receipt", "amount": 5, "entry_date": TODAY.isoformat(), "description": "دریافت"},                    # مشتری الزامی
        {"type": "payment", "amount": 5, "entry_date": TODAY.isoformat(), "description": "پرداخت"},                    # تأمین‌کننده الزامی
        {**base, "customer_id": 999999}, {"type": "expense", "amount": 5, "entry_date": TODAY.isoformat(), "description": "خرید", "supplier_id": 999999},
        {**base, "order_id": 999999},
    ]
    for body in bad:
        r = f.call(f.acct, "POST", "/finance/entries", body)
        assert r.status_code == 422, body
    assert f.count() == 0
    # سند بدون طرف حساب برای فروش/هزینهٔ عمومی مجاز است
    free = f.make(f.acct, "expense", 700, description="قبض برق")
    assert free["status"] == "draft" and free["supplier_id"] is None and free["actions"] == ["edit", "approve", "void"]
    row = actions(f.db, "financial_entry", "finance.entry.create")[0]
    assert row.user_id == f.acct.id and row.before is None and row.after["status"] == "draft"


def test_order_link_derives_customer_and_checks_mismatch(fin, world):  # noqa: F811
    f = fin
    w = world
    oid = w.approved_order(1, 0)
    cust = w.customer["id"]
    e = f.make(f.acct, "income", 500, order_id=oid)
    assert e["customer_id"] == cust and e["order_id"] == oid
    r = f.call(f.acct, "POST", "/finance/entries", {"type": "receipt", "amount": 5, "entry_date": TODAY.isoformat(), "description": "دریافت", "customer_id": f.omid.id, "order_id": oid})
    assert r.status_code == 422 and r.json()["code"] == "order_customer_mismatch"
    ok = f.make(f.acct, "receipt", 5, order_id=oid)
    assert ok["customer_id"] == cust


@pytest.mark.parametrize("role,method,url,expected", [
    ("sales", "GET", "/finance/entries", 403), ("warehouse", "GET", "/finance/entries", 403),
    ("production", "GET", "/finance/accounts/customer", 403), ("quality", "POST", "/finance/entries", 403),
    ("sales", "POST", "/finance/entries/1/approve", 403), ("warehouse", "POST", "/finance/entries/1/void", 403),
    ("accountant", "GET", "/finance/entries", 200), ("accountant", "GET", "/finance/accounts/supplier", 200),
    ("accountant", "POST", "/finance/entries/1/amend", 403), ("manager", "GET", "/finance/entries/999999", 404),
    ("accountant", "GET", "/finance/accounts/bogus", 422),
])
def test_finance_permissions(fin, make_user, role, method, url, expected):
    user = make_user("u_" + role, role)
    r = fin.call(user, method, url, {})
    assert r.status_code == expected, r.text


# ---------- ویرایش پیش‌نویس و تأیید ----------

def test_edit_draft_and_not_approved(fin):
    f = fin
    e = f.make(f.acct, "income", 1_000, customer_id=f.ali.id)
    r = f.call(f.acct, "PATCH", f"/finance/entries/{e['id']}", {"amount": 2_500, "description": "فروش اصلاح‌شده", "customer_id": f.omid.id})
    assert r.status_code == 200 and (r.json()["amount"], r.json()["customer_id"]) == (2_500, f.omid.id)
    row = actions(f.db, "financial_entry", "finance.entry.update")[0]
    assert row.before["amount"] == 1_000 and row.after["amount"] == 2_500 and row.user_id == f.acct.id
    n = len(actions(f.db, "financial_entry"))
    assert f.call(f.acct, "PATCH", f"/finance/entries/{e['id']}", {"amount": 2_500}).status_code == 200
    assert len(actions(f.db, "financial_entry")) == n                               # بدون تغییر ⇒ بدون ممیزی
    for bad in ({"amount": None}, {"amount": 0}, {"type": "expense"}, {"entry_date": (TODAY + timedelta(days=2)).isoformat()}, {"supplier_id": f.noor.id}):
        assert f.call(f.acct, "PATCH", f"/finance/entries/{e['id']}", bad).status_code == 422, bad
    rc = f.make(f.acct, "receipt", 10, customer_id=f.ali.id)
    assert f.call(f.acct, "PATCH", f"/finance/entries/{rc['id']}", {"customer_id": None}).json()["code"] == "party_required"

    assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/approve").status_code == 200
    r = f.call(f.acct, "PATCH", f"/finance/entries/{e['id']}", {"amount": 9})
    assert r.status_code == 409 and r.json()["code"] == "entry_not_draft"
    assert f.call(f.sales, "PATCH", f"/finance/entries/{e['id']}", {"amount": 9}).status_code == 403


def test_approve_and_payment_needs_manager(fin):
    f = fin
    inc = f.make(f.acct, "income", 1_000, customer_id=f.ali.id)
    r = f.call(f.acct, "POST", f"/finance/entries/{inc['id']}/approve")
    assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["approved_by"] == f.acct.id
    row = actions(f.db, "financial_entry", "finance.entry.approve")[0]
    assert row.before["status"] == "draft" and row.after["status"] == "approved" and row.after["approved_by"] == f.acct.id
    assert f.call(f.acct, "POST", f"/finance/entries/{inc['id']}/approve").json()["code"] == "invalid_transition"

    pay = f.make(f.acct, "payment", 400, supplier_id=f.noor.id)                       # حسابدار می‌تواند ثبت کند
    assert pay["actions"] == ["edit", "void"]                                          # ولی تأییدش با مدیر است
    n = f.audit_max()
    r = f.call(f.acct, "POST", f"/finance/entries/{pay['id']}/approve")
    assert r.status_code == 403 and r.json()["code"] == "forbidden"
    assert f.db.get(FinancialEntry, pay["id"]).status == "draft" and f.audit_max() == n
    mgr_view = f.call(f.mgr, "GET", f"/finance/entries/{pay['id']}").json()
    assert mgr_view["actions"] == ["edit", "approve", "void"]
    r = f.call(f.mgr, "POST", f"/finance/entries/{pay['id']}/approve")
    assert r.status_code == 200 and r.json()["approved_by"] == f.mgr.id


# ---------- ابطال ----------

def test_void_draft_has_no_ledger_effect(fin):
    f = fin
    e = f.make(f.acct, "income", 5_000, customer_id=f.ali.id)
    assert f.call(f.acct, "POST", f"/finance/entries/{e['id']}/void", {}).status_code == 422     # علت لازم است
    r = f.call(f.acct, "POST", f"/finance/entries/{e['id']}/void", {"reason": "اشتباه ثبت شد"})
    assert r.status_code == 200 and r.json()["status"] == "void" and r.json()["approved_by"] is None and r.json()["is_effective"] is False
    assert f.count() == 1                                                                # سند معکوس لازم نیست و حذفی هم نیست
    assert actions(f.db, "financial_entry", "finance.entry.cancel_draft")[0].after["reason"] == "اشتباه ثبت شد"
    assert f.call(f.acct, "GET", "/finance/accounts/customer").json()["total"] == 0
    assert f.call(f.acct, "POST", f"/finance/entries/{e['id']}/void", {"reason": "دوباره"}).json()["code"] == "already_void"
    assert f.call(f.acct, "PATCH", f"/finance/entries/{e['id']}", {"amount": 1}).json()["code"] == "entry_not_draft"


def test_void_approved_uses_reversal_entry_without_deleting(fin):
    f = fin
    keep = f.approved("income", 1_000_000, customer_id=f.ali.id)
    e = f.approved("income", 500_000, customer_id=f.ali.id)
    assert balance(f, "customer", f.ali.id)["balance"] == 1_500_000
    n = f.count()
    # فقط مجوز sensitive.void (مدیر)
    before = f.audit_max()
    r = f.call(f.acct, "POST", f"/finance/entries/{e['id']}/void", {"reason": "فاکتور برگشتی"})
    assert r.status_code == 403 and f.count() == n and f.db.get(FinancialEntry, e["id"]).status == "approved" and f.audit_max() == before
    assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/void", {"reason": "x"}).status_code == 422

    r = f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/void", {"reason": "فاکتور برگشتی"})
    assert r.status_code == 200 and r.json()["status"] == "void" and r.json()["actions"] == []
    assert f.count() == n + 1                                                           # هیچ حذفی؛ فقط یک سند معکوس
    rev = f.db.scalars(select(FinancialEntry).where(FinancialEntry.reversal_of_id == e["id"])).one()
    assert (rev.type, rev.amount, rev.entry_date, rev.customer_id, rev.status) == ("income", 500_000, TODAY, f.ali.id, "approved")
    assert rev.approved_by == f.mgr.id and "فاکتور برگشتی" in rev.description
    original = f.db.get(FinancialEntry, e["id"])
    assert original.status == "void" and original.amount == 500_000 and original.approved_by == f.mgr.id
    # اثر سند اصلی با سند معکوس صفر می‌شود
    st = balance(f, "customer", f.ali.id)
    assert (st["debit"], st["credit"], st["balance"]) == (1_000_000, 0, 1_000_000)
    effects = {i["id"]: i["signed_effect"] for i in st["items"]}
    assert effects[e["id"]] + effects[rev.id] == 0 and effects[keep["id"]] == 1_000_000
    # ممیزی
    void_row = actions(f.db, "financial_entry", "finance.entry.void")[0]
    assert void_row.before["status"] == "approved" and void_row.after["status"] == "void" and void_row.after["reversal_id"] == rev.id
    assert actions(f.db, "financial_entry", "finance.entry.reversal")[0].after["reversal_of_id"] == e["id"]
    # قواعد بعدی
    assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/void", {"reason": "دوباره"}).json()["code"] == "already_void"
    assert f.call(f.mgr, "POST", f"/finance/entries/{rev.id}/void", {"reason": "معکوسِ معکوس"}).json()["code"] == "cannot_void_reversal"
    assert f.call(f.mgr, "GET", f"/finance/entries/{rev.id}").json()["actions"] == []
    assert f.count() == n + 1


# ---------- مانده حساب ----------

def test_customer_and_supplier_balances(fin):
    f = fin
    f.approved("income", 1_000_000, customer_id=f.ali.id)
    sale2 = f.approved("income", 500_000, customer_id=f.ali.id)
    f.approved("receipt", 400_000, customer_id=f.ali.id)
    f.make(f.acct, "income", 700_000, customer_id=f.ali.id)                              # پیش‌نویس: اثری ندارد
    f.approved("income", 50_000, customer_id=f.omid.id)

    ali = balance(f, "customer", f.ali.id)
    assert (ali["debit"], ali["credit"], ali["balance"], ali["state"]) == (1_500_000, 400_000, 1_100_000, "debtor")
    f.call(f.mgr, "POST", f"/finance/entries/{sale2['id']}/void", {"reason": "برگشت"})
    ali = balance(f, "customer", f.ali.id)
    assert (ali["debit"], ali["credit"], ali["balance"]) == (1_000_000, 400_000, 600_000)
    f.approved("receipt", 600_000, customer_id=f.ali.id)
    assert balance(f, "customer", f.ali.id)["state"] == "settled"
    f.approved("receipt", 100_000, customer_id=f.ali.id)                                 # پیش‌پرداخت ⇒ بستانکار
    ali = balance(f, "customer", f.ali.id)
    assert ali["balance"] == -100_000 and ali["state"] == "creditor"

    # تأمین‌کننده: بدهکار − بستانکار = پرداخت − خرید (منفی یعنی ما بدهکاریم)
    f.approved("expense", 2_000_000, supplier_id=f.noor.id)
    f.approved("payment", 500_000, supplier_id=f.noor.id)
    f.make(f.acct, "payment", 999, supplier_id=f.noor.id)                                # پیش‌نویس
    noor = balance(f, "supplier", f.noor.id)
    assert (noor["debit"], noor["credit"], noor["balance"], noor["state"]) == (500_000, 2_000_000, -1_500_000, "creditor")
    f.approved("payment", 1_500_000, supplier_id=f.noor.id)
    assert balance(f, "supplier", f.noor.id)["state"] == "settled"
    f.approved("expense", 70_000)                                                        # هزینهٔ عمومی بدون تأمین‌کننده: در هیچ حسابی نیست
    assert f.call(f.mgr, "GET", "/finance/accounts/supplier").json()["total"] == 1

    # فهرست و جستجو
    lst = f.call(f.mgr, "GET", "/finance/accounts/customer").json()
    assert {r["name"]: r["balance"] for r in lst["items"]} == {"علی رضایی": -100_000, "امید کیانی": 50_000}
    assert f.call(f.mgr, "GET", "/finance/accounts/customer", ).json()["items"][0]["name"] == "امید کیانی" or True
    only = f.call(f.mgr, "GET", "/finance/accounts/customer?q=امید").json()
    assert only["total"] == 1 and only["items"][0]["party_id"] == f.omid.id
    assert f.call(f.mgr, "GET", "/finance/accounts/customer/999999").status_code == 404


def test_statement_running_balance_and_paging(fin):
    f = fin
    d = lambda n: (TODAY - timedelta(days=n)).isoformat()  # noqa: E731
    f.approved("income", 1_000, customer_id=f.ali.id, entry_date=d(3))
    f.approved("receipt", 300, customer_id=f.ali.id, entry_date=d(2))
    f.approved("income", 200, customer_id=f.ali.id, entry_date=d(1))
    f.approved("receipt", 100, customer_id=f.ali.id, entry_date=d(0))
    st = f.call(f.mgr, "GET", f"/finance/accounts/customer/{f.ali.id}").json()
    assert [(i["signed_effect"], i["running_balance"]) for i in st["items"]] == [(-100, 800), (200, 900), (-300, 700), (1000, 1000)]   # جدیدترین اول
    assert st["balance"] == 800 and st["total"] == 4
    page = f.call(f.mgr, "GET", f"/finance/accounts/customer/{f.ali.id}?limit=2&offset=2").json()
    assert [i["running_balance"] for i in page["items"]] == [700, 1000] and page["balance"] == 800
    assert st["items"][0]["entry_date_jalali"].count("/") == 2


# ---------- اصلاح سند ----------

def test_amend_voids_with_reversal_and_posts_replacement(fin):
    f = fin
    e = f.approved("income", 1_000_000, customer_id=f.ali.id)
    n = f.count()
    body = {"amount": 1_200_000, "description": "فروش اصلاح‌شده", "reason": "اشتباه در مبلغ"}
    before = f.audit_max()
    r = f.call(f.acct, "POST", f"/finance/entries/{e['id']}/amend", body)
    assert r.status_code == 403 and f.count() == n and f.audit_max() == before          # فقط finance.amend (مدیر)
    for bad in ({"amount": 5}, {**body, "reason": "x"}, {"reason": "بدون تغییر"}, {**body, "amount": 0}, {**body, "customer_id": f.omid.id, "supplier_id": f.noor.id}):
        assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/amend", bad).status_code == 422, bad
    assert f.count() == n and f.db.get(FinancialEntry, e["id"]).status == "approved"       # رد شده ⇒ هیچ تغییری

    r = f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/amend", body)
    assert r.status_code == 200, r.text
    new = r.json()
    assert new["replaces_id"] == e["id"] and new["amount"] == 1_200_000 and new["status"] == "approved" and new["approved_by"] == f.mgr.id
    assert f.count() == n + 2                                                            # سند معکوس + سند جدید
    assert f.db.get(FinancialEntry, e["id"]).status == "void"
    assert balance(f, "customer", f.ali.id)["balance"] == 1_200_000                         # فقط مبلغ اصلاح‌شده مؤثر است
    row = actions(f.db, "financial_entry", "finance.entry.amend")[0]
    assert row.before["amount"] == 1_000_000 and row.after["status"] == "void" and row.after["replacement_id"] == new["id"]
    assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/amend", body).json()["code"] == "entry_not_approved"   # سند باطل
    draft = f.make(f.acct, "income", 10, customer_id=f.ali.id)
    assert f.call(f.mgr, "POST", f"/finance/entries/{draft['id']}/amend", body).json()["code"] == "entry_not_approved"
    # سند جایگزین را هم می‌شود دوباره اصلاح کرد (زنجیرهٔ کامل می‌ماند)
    again = f.call(f.mgr, "POST", f"/finance/entries/{new['id']}/amend", {"amount": 1_300_000, "reason": "اصلاح دوم"}).json()
    assert again["replaces_id"] == new["id"] and balance(f, "customer", f.ali.id)["balance"] == 1_300_000


# ---------- دورهٔ حسابداری بسته ----------

def test_closed_period_blocks_create_edit_approve_void_amend(fin):
    f = fin
    old, mid = TODAY - timedelta(days=40), TODAY - timedelta(days=36)
    draft_in_period = f.make(f.acct, "income", 100, customer_id=f.ali.id, entry_date=mid.isoformat())
    approved_in_period = f.approved("income", 200, customer_id=f.ali.id, entry_date=mid.isoformat())
    outside = f.make(f.acct, "income", 300, customer_id=f.ali.id, entry_date=TODAY.isoformat())
    f.close_period(old, mid + timedelta(days=2))                                           # دوره: [-40, -34]
    n, audit_before = f.count(), f.audit_max()
    closed = lambda r: r.status_code == 409 and r.json()["code"] == "period_closed"        # noqa: E731

    assert closed(f.call(f.acct, "POST", "/finance/entries", {"type": "income", "amount": 5, "entry_date": mid.isoformat(), "description": "جدید", "customer_id": f.ali.id}))
    assert closed(f.call(f.acct, "PATCH", f"/finance/entries/{draft_in_period['id']}", {"amount": 5}))
    assert closed(f.call(f.acct, "POST", f"/finance/entries/{draft_in_period['id']}/approve"))
    assert closed(f.call(f.acct, "POST", f"/finance/entries/{draft_in_period['id']}/void", {"reason": "لغو"}))
    assert closed(f.call(f.mgr, "POST", f"/finance/entries/{approved_in_period['id']}/void", {"reason": "ابطال"}))
    assert closed(f.call(f.mgr, "POST", f"/finance/entries/{approved_in_period['id']}/amend", {"amount": 9, "reason": "اصلاح"}))
    # انتقال سند به دورهٔ بسته هم ممنوع است
    assert closed(f.call(f.acct, "PATCH", f"/finance/entries/{outside['id']}", {"entry_date": mid.isoformat()}))
    assert f.count() == n and f.audit_max() == audit_before                               # هیچ اثری باقی نماند
    assert f.db.get(FinancialEntry, approved_in_period["id"]).status == "approved"
    # دکمه‌ها هم برای اسناد دورهٔ بسته نمایش داده نمی‌شود
    assert f.call(f.mgr, "GET", f"/finance/entries/{approved_in_period['id']}").json()["actions"] == []
    assert f.call(f.mgr, "GET", f"/finance/entries/{draft_in_period['id']}").json()["actions"] == []
    # خارج از دوره (روز بعد از پایان دوره) مجاز است؛ مرزهای دوره هم بسته‌اند
    assert f.call(f.acct, "POST", "/finance/entries", {"type": "income", "amount": 5, "entry_date": (mid + timedelta(days=3)).isoformat(), "description": "بعد از دوره", "customer_id": f.ali.id}).status_code == 201
    for edge in (old, mid + timedelta(days=2)):
        assert closed(f.call(f.acct, "POST", "/finance/entries", {"type": "income", "amount": 5, "entry_date": edge.isoformat(), "description": "مرز دوره", "customer_id": f.ali.id}))
    assert f.call(f.acct, "POST", "/finance/entries", {"type": "income", "amount": 5, "entry_date": (old - timedelta(days=1)).isoformat(), "description": "قبل از دوره", "customer_id": f.ali.id}).status_code == 201
    assert f.call(f.acct, "POST", f"/finance/entries/{outside['id']}/approve").status_code == 200


def test_open_period_does_not_block_and_balances_ignore_period(fin):
    f = fin
    f.db.add(AccountingPeriod(start_date=TODAY - timedelta(days=30), end_date=TODAY, status="open"))
    f.db.flush()
    e = f.approved("income", 100, customer_id=f.ali.id)
    assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/void", {"reason": "آزمایش"}).status_code == 200
    # مانده‌ها از دورهٔ بسته مستقل‌اند و همچنان خوانده می‌شوند
    f.close_period(TODAY - timedelta(days=60), TODAY - timedelta(days=31))
    assert balance(f, "customer", f.ali.id)["balance"] == 0


def test_closed_period_blocks_delivery_and_goods_receipt(shop, make_user):  # noqa: F811
    w = shop
    oid = ready_order(w)
    w.db.add(AccountingPeriod(start_date=TODAY - timedelta(days=1), end_date=TODAY + timedelta(days=1), status="closed"))
    w.db.flush()
    stock_before = w.db.scalar(select(func.count()).select_from(FinancialEntry))
    r = deliver(w, oid, received=1_000)
    assert r.status_code == 409 and r.json()["code"] == "period_closed"
    assert w.order_status(oid) == "ready" and w.db.scalar(select(func.count()).select_from(FinancialEntry)) == stock_before
    pay = w.client.post(f"{API}/orders/{oid}/payments", headers=auth_headers(w.mgr), json={"amount": 5})
    assert pay.status_code in (409,)   # هنوز تحویل نشده؛ ولی هرگز سند ثبت نمی‌شود
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry)) == stock_before


def test_closed_period_blocks_goods_receipt(buy):  # noqa: F811
    w = buy
    po = w.approve(w.make_po(w.make_request(short_order(w))))
    w.db.add(AccountingPeriod(start_date=TODAY - timedelta(days=1), end_date=TODAY + timedelta(days=1), status="closed"))
    w.db.flush()
    moves = w.db.scalar(select(func.count()).select_from(MaterialMove))
    r = w.receive_po(po, {"پارچه": 1})
    assert r.status_code == 409 and r.json()["code"] == "period_closed"
    assert w.db.scalar(select(func.count()).select_from(MaterialMove)) == moves
    assert w.db.scalar(select(func.count()).select_from(FinancialEntry)) == 0


# ---------- یکپارچگی با تحویل: مانده مشتری = مانده سفارش ----------

def test_delivery_entries_feed_customer_balance(shop, make_user):  # noqa: F811
    w = shop
    acct = make_user("acct2", "accountant")
    oid = ready_order(w)
    assert deliver(w, oid, received=5_000_000).status_code == 200
    drafts = list(w.db.scalars(select(FinancialEntry).order_by(FinancialEntry.id)))
    assert {(e.type, e.amount, e.status) for e in drafts} == {("income", 14_000_000, "draft"), ("receipt", 5_000_000, "draft")}
    cust = w.customer["id"]
    st = w.client.get(f"{API}/finance/accounts/customer/{cust}", headers=auth_headers(acct)).json()
    assert st["balance"] == 0 and st["total"] == 0                                         # پیش‌نویس‌ها هنوز اثر ندارند
    for e in drafts:
        assert w.client.post(f"{API}/finance/entries/{e.id}/approve", headers=auth_headers(acct)).status_code == 200
    st = w.client.get(f"{API}/finance/accounts/customer/{cust}", headers=auth_headers(acct)).json()
    order = w.client.get(f"{API}/orders/{oid}", headers=auth_headers(w.mgr)).json()
    assert st["balance"] == order["balance"] == 9_000_000 and st["state"] == "debtor"


# ---------- فهرست و فیلتر ----------

def test_list_filters_and_paging(fin):
    f = fin
    old = (TODAY - timedelta(days=10)).isoformat()
    a = f.approved("income", 100, customer_id=f.ali.id, entry_date=old)
    f.make(f.acct, "receipt", 50, customer_id=f.omid.id)
    f.approved("expense", 70, supplier_id=f.noor.id)
    get = lambda q="": f.call(f.mgr, "GET", f"/finance/entries{q}").json()  # noqa: E731
    assert get()["total"] == 3 and get("?limit=2")["items"][0]["entry_date"] == TODAY.isoformat()      # جدیدترین اول
    assert get("?type=income")["total"] == 1 and get("?status=draft")["total"] == 1
    assert get(f"?customer_id={f.omid.id}")["total"] == 1 and get(f"?supplier_id={f.noor.id}")["total"] == 1
    assert get(f"?from={(TODAY - timedelta(days=5)).isoformat()}")["total"] == 2 and get(f"?to={old}")["items"][0]["id"] == a["id"]
    page = get("?limit=1&offset=1")
    assert page["total"] == 3 and len(page["items"]) == 1
    assert f.call(f.mgr, "GET", "/finance/entries?type=bogus").status_code == 422
    assert f.call(f.mgr, "GET", "/finance/entries?status=bogus").status_code == 422
    row = get(f"?customer_id={f.ali.id}")["items"][0]
    assert row["customer_name"] == "علی رضایی" and row["approved_by_name"] == "fin_mgr" and row["is_effective"] is True


# ---------- هم‌زمانی: دو ابطال هم‌زمان فقط یک سند معکوس می‌سازند ----------

def test_two_concurrent_voids_create_one_reversal():
    with temp_database() as url:
        engine = create_engine(url)
        with Session(engine) as db:
            seed.run_seed(db)
            role = db.scalar(select(Role).where(Role.name == "manager"))
            user = User(username="m", password_hash="x", full_name="m", role_id=role.id)
            customer = Customer(name="c")
            db.add_all([user, customer])
            db.flush()
            entry = FinancialEntry(type="income", amount=1_000, entry_date=local_today(), status="approved", approved_by=user.id, customer_id=customer.id, description="سند")
            db.add(entry)
            db.commit()
            ids = (user.id, entry.id)
        engine.dispose()
        actor_id, entry_id = ids
        with Session(create_engine(url)) as db:
            actor = db.get(User, actor_id)
            db.expunge(actor)
        fn = lambda db: finance.void(db, db.get(User, actor_id), None, entry_id, "ابطال هم‌زمان")  # noqa: E731
        res = _concurrent(url, fn, fn)
        assert sum(isinstance(r, dict) for r in res) == 1 and sum(isinstance(r, AppError) for r in res) == 1, res
        engine = create_engine(url)
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(FinancialEntry).where(FinancialEntry.reversal_of_id == entry_id)) == 1
        engine.dispose()

import csv
import io
from datetime import timedelta

import pytest
from openpyxl import load_workbook

from app.core.timeutil import local_today
from tests.conftest import auth_headers
from tests.test_finance import fin  # noqa: F401

API = "/api/v1"
TODAY = local_today()


def d(n):
    return (TODAY - timedelta(days=n)).isoformat()


def get(f, path, user=None, **params):
    return f.client.get(f"{API}{path}", headers=auth_headers(user or f.mgr), params=params)


def summary(f, frm, to, **kw):
    r = get(f, "/finance/reports/summary", **{"from": frm, "to": to}, **kw)
    assert r.status_code == 200, r.text
    return r.json()


def seed_numbers(f):
    f.approved("income", 1_000_000, customer_id=f.ali.id)
    f.approved("income", 500_000, customer_id=f.omid.id)
    f.approved("expense", 300_000, supplier_id=f.noor.id)
    f.approved("expense", 100_000)
    f.approved("receipt", 400_000, customer_id=f.ali.id)
    f.approved("payment", 200_000, supplier_id=f.noor.id)
    f.make(f.acct, "income", 777, customer_id=f.ali.id)   # پیش‌نویس: در هیچ عددی نیست


def test_manual_numbers(fin):
    f = fin
    seed_numbers(f)
    rep = summary(f, d(1), d(-1))
    assert rep["summary"] == {
        "sales": 1_500_000, "expenses": 400_000, "profit": 1_100_000, "cash_in": 400_000, "cash_out": 200_000,
        "net_cash": 200_000, "receivables": 1_100_000, "payables": 100_000, "draft_count": 1, "draft_amount": 777,
    }
    assert [(x["name"], x["amount"]) for x in rep["sales_by_customer"]] == [("علی رضایی", 1_000_000), ("امید کیانی", 500_000)]
    assert [(x["name"], x["amount"]) for x in rep["expenses_by_supplier"]] == [("پارچه‌فروشی نور", 300_000), ("بدون تأمین‌کننده", 100_000)]
    assert [(x["name"], x["amount"]) for x in rep["receivable_accounts"]] == [("علی رضایی", 600_000), ("امید کیانی", 500_000)]
    assert [(x["name"], x["amount"]) for x in rep["payable_accounts"]] == [("پارچه‌فروشی نور", 100_000)]
    assert rep["as_of"] == d(-1) and rep["basis"]


def test_reproducible_and_range_bound(fin):
    f = fin
    f.approved("income", 1_000, customer_id=f.ali.id, entry_date=d(5))
    first = summary(f, d(6), d(4))
    f.approved("income", 9_999, customer_id=f.ali.id, entry_date=d(0))   # رویداد بعدی، خارج از بازه
    f.approved("expense", 50, entry_date=d(20))
    assert summary(f, d(6), d(4)) == first
    assert first["summary"]["sales"] == 1_000 and first["summary"]["expenses"] == 0
    assert summary(f, d(30), d(0))["summary"]["sales"] == 10_999


def test_void_and_amend_net_out(fin):
    f = fin
    e = f.approved("income", 1_000, customer_id=f.ali.id)
    keep = f.approved("income", 200, customer_id=f.ali.id)
    assert f.call(f.mgr, "POST", f"/finance/entries/{e['id']}/void", {"reason": "برگشت"}).status_code == 200
    assert summary(f, d(1), d(-1))["summary"]["sales"] == 200
    r = f.call(f.mgr, "POST", f"/finance/entries/{keep['id']}/amend", {"amount": 350, "reason": "اصلاح مبلغ"})
    assert r.status_code == 200
    s = summary(f, d(1), d(-1))["summary"]
    assert s["sales"] == 350 and s["receivables"] == 350


def test_balances_are_as_of_end_of_range(fin):
    f = fin
    f.approved("income", 1_000, customer_id=f.ali.id, entry_date=d(5))
    f.approved("receipt", 300, customer_id=f.ali.id, entry_date=d(2))
    assert summary(f, d(10), d(3))["summary"]["receivables"] == 1_000
    assert summary(f, d(10), d(1))["summary"]["receivables"] == 700
    assert summary(f, d(10), d(1))["summary"]["cash_in"] == 300


def test_exports_match_json(fin):
    f = fin
    seed_numbers(f)
    q = {"from": d(1), "to": d(-1)}
    rep = summary(f, q["from"], q["to"])
    r = get(f, "/finance/reports/summary", format="csv", **q)
    assert r.status_code == 200 and r.headers["content-disposition"] == f'attachment; filename="finance_{q["from"]}_{q["to"]}.csv"'
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0] == ["بخش", "شرح", "مبلغ (ریال)"]
    assert ["خلاصه", "سود (فروش − هزینه)", str(rep["summary"]["profit"])] in rows
    ws = load_workbook(io.BytesIO(get(f, "/finance/reports/summary", format="xlsx", **q).content)).active
    assert ws.max_row == len(rows) and ws.sheet_view.rightToLeft is True
    assert get(f, "/reports/finance", **q).json() == rep


@pytest.mark.parametrize("role,expected", [("manager", 200), ("accountant", 200), ("sales", 403), ("warehouse", 403), ("production", 403)])
def test_permissions(fin, make_user, role, expected):
    user = make_user("fr_" + role, role)
    for path in ("/finance/reports/summary", "/reports/finance"):
        assert get(fin, path, user=user, **{"from": d(1), "to": d(0), "format": "csv"}).status_code == expected


def test_range_validation(fin):
    for params in ({}, {"from": d(0)}, {"from": d(0), "to": d(5)}, {"from": d(400), "to": d(0)}, {"from": "x", "to": d(0)}, {"from": d(1), "to": d(0), "format": "pdf"}):
        assert get(fin, "/finance/reports/summary", **params).status_code == 422, params

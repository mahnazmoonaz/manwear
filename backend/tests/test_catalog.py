import pytest
from sqlalchemy import func, select

from app.models import AuditLog, BomItem, Customer, Material, Product, ProductVariant
from tests.conftest import auth_headers

API = "/api/v1"


def audits(db, entity=None):
    q = select(AuditLog).order_by(AuditLog.id)
    if entity:
        q = q.where(AuditLog.entity == entity)
    return list(db.scalars(q))


@pytest.fixture
def admin(make_user):
    return make_user("boss", "admin")


@pytest.fixture
def h(admin):
    return auth_headers(admin)


def mk_product(client, h, name="کت"):
    r = client.post(f"{API}/products", headers=h, json={"name": name})
    assert r.status_code == 201, r.text
    return r.json()


def mk_material(client, h, name="پارچه", unit="متر", min_stock=5):
    r = client.post(f"{API}/materials", headers=h, json={"name": name, "unit": unit, "min_stock": min_stock})
    assert r.status_code == 201, r.text
    return r.json()


# ---------- BOM: ماده تکراری رد می‌شود ----------

def test_bom_duplicate_material_is_rejected(client, seeded, h):
    p = mk_product(client, h)
    m = mk_material(client, h)
    url = f"{API}/products/{p['id']}/bom"
    ok = client.post(url, headers=h, json={"material_id": m["id"], "qty_per_unit": 1.5, "waste_percent": 5})
    assert ok.status_code == 201
    body = ok.json()
    assert body["material_name"] == "پارچه" and body["qty_per_unit"] == 1.5 and body["waste_percent"] == 5

    audit_count = len(audits(seeded))
    dup = client.post(url, headers=h, json={"material_id": m["id"], "qty_per_unit": 2})
    assert dup.status_code == 409 and dup.json()["code"] == "bom_duplicate_material"
    assert seeded.scalar(select(func.count()).select_from(BomItem)) == 1
    assert len(audits(seeded)) == audit_count  # رد شده؛ اثری ثبت نشده

    items = client.get(url, headers=h).json()
    assert [i["material_id"] for i in items] == [m["id"]]


def test_bom_validation_and_inactive_rules(client, seeded, h):
    p = mk_product(client, h)
    m = mk_material(client, h)
    url = f"{API}/products/{p['id']}/bom"
    for body in (
        {"material_id": m["id"], "qty_per_unit": 0},
        {"material_id": m["id"], "qty_per_unit": -1},
        {"material_id": m["id"], "qty_per_unit": 1, "waste_percent": 101},
        {"material_id": m["id"], "qty_per_unit": 1, "waste_percent": -1},
        {"qty_per_unit": 1},
    ):
        r = client.post(url, headers=h, json=body)
        assert r.status_code == 422 and r.json()["code"] == "validation_error", body
    assert client.post(url, headers=h, json={"material_id": 999999, "qty_per_unit": 1}).json()["code"] == "material_not_found"
    assert seeded.scalar(select(func.count()).select_from(BomItem)) == 0

    client.delete(f"{API}/materials/{m['id']}", headers=h)
    r = client.post(url, headers=h, json={"material_id": m["id"], "qty_per_unit": 1})
    assert r.status_code == 422 and r.json()["code"] == "material_inactive"

    client.delete(f"{API}/products/{p['id']}", headers=h)
    m2 = mk_material(client, h, name="آستر")
    r = client.post(url, headers=h, json={"material_id": m2["id"], "qty_per_unit": 1})
    assert r.status_code == 409 and r.json()["code"] == "product_inactive"


def test_bom_update_delete_are_audited(client, seeded, h):
    p = mk_product(client, h)
    m = mk_material(client, h)
    url = f"{API}/products/{p['id']}/bom"
    item = client.post(url, headers=h, json={"material_id": m["id"], "qty_per_unit": 1.5}).json()

    r = client.patch(f"{url}/{item['id']}", headers=h, json={"qty_per_unit": 2.25, "waste_percent": 7.5})
    assert r.status_code == 200 and r.json()["qty_per_unit"] == 2.25 and r.json()["waste_percent"] == 7.5
    row = audits(seeded, "bom_item")[-1]
    assert row.action == "bom_item.update"
    assert row.before["qty_per_unit"] != row.after["qty_per_unit"]

    # بدون تغییر واقعی لاگی ثبت نمی‌شود
    n = len(audits(seeded))
    assert client.patch(f"{url}/{item['id']}", headers=h, json={"qty_per_unit": 2.25}).status_code == 200
    assert len(audits(seeded)) == n

    assert client.delete(f"{url}/{item['id']}", headers=h).status_code == 204
    row = audits(seeded, "bom_item")[-1]
    assert row.action == "bom_item.delete" and row.before["material_id"] == m["id"] and row.after is None
    assert client.get(url, headers=h).json() == []
    assert client.delete(f"{url}/{item['id']}", headers=h).json()["code"] == "bom_item_not_found"


def test_bom_item_of_other_product_is_not_reachable(client, h):
    p1, p2 = mk_product(client, h, "کت"), mk_product(client, h, "شلوار")
    m = mk_material(client, h)
    item = client.post(f"{API}/products/{p1['id']}/bom", headers=h, json={"material_id": m["id"], "qty_per_unit": 1}).json()
    r = client.patch(f"{API}/products/{p2['id']}/bom/{item['id']}", headers=h, json={"qty_per_unit": 3})
    assert r.status_code == 404


# ---------- مشتری: CRUD، حذف نرم، ممیزی ----------

def test_customer_crud_soft_delete_and_audit(client, seeded, h, admin):
    r = client.post(f"{API}/customers", headers=h, json={"name": "  علی رضایی ", "phone": "۰۹۱۲۳۴۵۶۷۸۹", "address": "تهران"})
    assert r.status_code == 201
    c = r.json()
    assert c["name"] == "علی رضایی" and c["phone"] == "09123456789" and c["is_active"] is True
    row = audits(seeded, "customer")[0]
    assert (row.action, row.user_id, row.before) == ("customer.create", admin.id, None)
    assert row.after["name"] == "علی رضایی"
    assert seeded.get(Customer, c["id"]).created_by == admin.id

    r = client.patch(f"{API}/customers/{c['id']}", headers=h, json={"address": "کرج"})
    assert r.status_code == 200 and r.json()["address"] == "کرج"
    row = audits(seeded, "customer")[-1]
    assert row.action == "customer.update" and row.before["address"] == "تهران" and row.after["address"] == "کرج"

    n = len(audits(seeded))
    client.patch(f"{API}/customers/{c['id']}", headers=h, json={"address": "کرج"})
    assert len(audits(seeded)) == n

    r = client.delete(f"{API}/customers/{c['id']}", headers=h)
    assert r.status_code == 200 and r.json()["is_active"] is False
    assert seeded.get(Customer, c["id"]) is not None  # پاک نشده
    assert audits(seeded, "customer")[-1].action == "customer.deactivate"

    r = client.patch(f"{API}/customers/{c['id']}", headers=h, json={"is_active": True})
    assert r.json()["is_active"] is True


def test_customer_validation(client, seeded, h):
    count = seeded.scalar(select(func.count()).select_from(Customer))
    for body in ({"name": ""}, {"name": "   "}, {}, {"name": "x", "phone": "abc"}, {"name": "x", "bogus": 1}):
        r = client.post(f"{API}/customers", headers=h, json=body)
        assert r.status_code == 422 and r.json()["code"] == "validation_error", body
    c = client.post(f"{API}/customers", headers=h, json={"name": "الف"}).json()
    assert client.patch(f"{API}/customers/{c['id']}", headers=h, json={"name": None}).status_code == 422
    assert client.patch(f"{API}/customers/{c['id']}", headers=h, json={"is_active": None}).status_code == 422
    assert client.get(f"{API}/customers/999999", headers=h).json()["code"] == "customer_not_found"
    assert seeded.scalar(select(func.count()).select_from(Customer)) == count + 1


def test_list_search_filter_and_pagination(client, h):
    for i in range(5):
        client.post(f"{API}/customers", headers=h, json={"name": f"مشتری {i}", "phone": f"0912000000{i}"})
    client.post(f"{API}/customers", headers=h, json={"name": "100%_خاص"})
    r = client.get(f"{API}/customers", headers=h, params={"limit": 2, "offset": 0}).json()
    assert r["total"] == 6 and len(r["items"]) == 2 and r["limit"] == 2
    page2 = client.get(f"{API}/customers", headers=h, params={"limit": 2, "offset": 2}).json()["items"]
    assert not {i["id"] for i in r["items"]} & {i["id"] for i in page2}

    # نویسه‌های ویژه LIKE خنثی‌اند
    assert client.get(f"{API}/customers", headers=h, params={"q": "%"}).json()["total"] == 1
    assert client.get(f"{API}/customers", headers=h, params={"q": "_"}).json()["total"] == 1
    # جستجو با ارقام فارسی روی تلفن
    assert client.get(f"{API}/customers", headers=h, params={"q": "۰۹۱۲۰۰۰۰۰۰۳"}).json()["total"] == 1

    first = r["items"][0]["id"]
    client.delete(f"{API}/customers/{first}", headers=h)
    assert client.get(f"{API}/customers", headers=h, params={"is_active": "true"}).json()["total"] == 5
    assert client.get(f"{API}/customers", headers=h, params={"is_active": "false"}).json()["total"] == 1
    assert client.get(f"{API}/customers", headers=h, params={"limit": 0}).status_code == 422
    assert client.get(f"{API}/customers", headers=h, params={"limit": 201}).status_code == 422


# ---------- تأمین‌کننده و ماده ----------

def test_supplier_crud(client, seeded, h):
    s = client.post(f"{API}/suppliers", headers=h, json={"name": "پارچه‌فروشی نور", "phone": "021-555"}).json()
    assert s["is_active"] is True
    assert client.delete(f"{API}/suppliers/{s['id']}", headers=h).json()["is_active"] is False
    assert [a.action for a in audits(seeded, "supplier")] == ["supplier.create", "supplier.deactivate"]


def test_material_min_stock_rules(client, seeded, h):
    m = mk_material(client, h, min_stock=2.5)
    assert m["min_stock"] == 2.5
    assert mk_material(client, h, name="دکمه", unit="عدد", min_stock=0)["min_stock"] == 0
    count = seeded.scalar(select(func.count()).select_from(Material))
    for body in (
        {"name": "x", "unit": "متر", "min_stock": -1},
        {"name": "x", "unit": "", "min_stock": 1},
        {"name": "x", "min_stock": 1},
        {"name": "x", "unit": "متر", "min_stock": 1.2345},
    ):
        assert client.post(f"{API}/materials", headers=h, json=body).status_code == 422, body
    assert client.patch(f"{API}/materials/{m['id']}", headers=h, json={"min_stock": -5}).status_code == 422
    assert seeded.scalar(select(func.count()).select_from(Material)) == count
    # min_stock پیش‌فرض صفر
    r = client.post(f"{API}/materials", headers=h, json={"name": "زیپ", "unit": "عدد"})
    assert r.json()["min_stock"] == 0


# ---------- محصول و انواع ----------

def test_variants_unique_sku_and_combo(client, seeded, h):
    p1, p2 = mk_product(client, h, "کت"), mk_product(client, h, "شلوار")
    url = f"{API}/products/{p1['id']}/variants"
    v = client.post(url, headers=h, json={"size": "L", "color": "مشکی", "sku": "COAT-L-BLK"})
    assert v.status_code == 201 and v.json()["product_id"] == p1["id"]

    r = client.post(url, headers=h, json={"size": "M", "color": "مشکی", "sku": "COAT-L-BLK"})
    assert r.status_code == 409 and r.json()["code"] == "sku_taken"
    r = client.post(url, headers=h, json={"size": "L", "color": "مشکی", "sku": "OTHER"})
    assert r.status_code == 409 and r.json()["code"] == "variant_duplicate"
    # sku در محصول دیگر هم یکتا باید باشد
    r = client.post(f"{API}/products/{p2['id']}/variants", headers=h, json={"size": "L", "color": "مشکی", "sku": "COAT-L-BLK"})
    assert r.status_code == 409 and r.json()["code"] == "sku_taken"
    # همین ترکیب در محصول دیگر مجاز است
    assert client.post(f"{API}/products/{p2['id']}/variants", headers=h, json={"size": "L", "color": "مشکی", "sku": "PANT-L-BLK"}).status_code == 201
    assert seeded.scalar(select(func.count()).select_from(ProductVariant)) == 2

    vid = v.json()["id"]
    assert client.patch(f"{url}/{vid}", headers=h, json={"sku": "COAT-L-BLK"}).status_code == 200  # خودش را نگه می‌دارد
    assert client.patch(f"{url}/{vid}", headers=h, json={"sku": None}).status_code == 422
    # تنوع محصول دیگر از مسیر این محصول پیدا نمی‌شود
    other = client.get(f"{API}/products/{p2['id']}/variants", headers=h).json()[0]["id"]
    assert client.patch(f"{url}/{other}", headers=h, json={"color": "سرمه‌ای"}).status_code == 404

    r = client.delete(f"{url}/{vid}", headers=h)
    assert r.json()["is_active"] is False and seeded.get(ProductVariant, vid) is not None
    assert audits(seeded, "product_variant")[-1].action == "product_variant.deactivate"
    assert len(client.get(url, headers=h, params={"is_active": "true"}).json()) == 0


def test_product_soft_delete_keeps_bom_and_variants(client, seeded, h):
    p = mk_product(client, h)
    m = mk_material(client, h)
    client.post(f"{API}/products/{p['id']}/variants", headers=h, json={"size": "L", "color": "مشکی", "sku": "S1"})
    client.post(f"{API}/products/{p['id']}/bom", headers=h, json={"material_id": m["id"], "qty_per_unit": 1})
    assert client.delete(f"{API}/products/{p['id']}", headers=h).json()["is_active"] is False
    assert seeded.get(Product, p["id"]) is not None
    assert len(client.get(f"{API}/products/{p['id']}/bom", headers=h).json()) == 1
    assert len(client.get(f"{API}/products/{p['id']}/variants", headers=h).json()) == 1
    assert client.get(f"{API}/products/999999/bom", headers=h).json()["code"] == "product_not_found"


# ---------- مجوز سمت سرور ----------

@pytest.mark.parametrize("role,method,url,body,expected", [
    ("sales", "POST", "/customers", {"name": "الف"}, 201),
    ("sales", "GET", "/products", None, 200),
    ("sales", "POST", "/products", {"name": "x"}, 403),
    ("sales", "POST", "/materials", {"name": "x", "unit": "متر"}, 403),
    ("sales", "GET", "/suppliers", None, 403),
    ("warehouse", "GET", "/customers", None, 403),
    ("warehouse", "GET", "/materials", None, 200),
    ("warehouse", "POST", "/materials", {"name": "x", "unit": "متر"}, 403),
    ("warehouse", "GET", "/suppliers", None, 200),
    ("warehouse", "POST", "/suppliers", {"name": "x"}, 403),
    ("production", "GET", "/products", None, 200),
    ("production", "POST", "/products", {"name": "x"}, 403),
    ("production", "GET", "/products/1/bom", None, 404),
    ("production", "POST", "/products/1/bom", {"material_id": 1, "qty_per_unit": 1}, 403),
    ("quality", "GET", "/customers", None, 403),
    ("quality", "GET", "/products", None, 403),
    ("accountant", "GET", "/customers", None, 200),
    ("accountant", "PATCH", "/customers/1", {"name": "x"}, 403),
    ("accountant", "DELETE", "/suppliers/1", None, 403),
    ("manager", "POST", "/products", {"name": "کت مدیر"}, 201),
])
def test_role_permissions_enforced_server_side(client, seeded, make_user, role, method, url, body, expected):
    user = make_user("u_" + role, role)
    r = client.request(method, API + url, headers=auth_headers(user), json=body)
    assert r.status_code == expected, r.text
    if expected == 403:
        assert r.json()["code"] == "forbidden"


def test_forbidden_writes_change_nothing(client, seeded, make_user):
    sales = make_user("seller", "sales")
    before_products = seeded.scalar(select(func.count()).select_from(Product))
    before_audit = len(audits(seeded))
    client.post(f"{API}/products", headers=auth_headers(sales), json={"name": "هک"})
    assert seeded.scalar(select(func.count()).select_from(Product)) == before_products
    assert len(audits(seeded)) == before_audit

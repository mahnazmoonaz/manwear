from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.models import AuditLog, BomItem, Customer, Material, Product, ProductVariant, Supplier
from tests.conftest import auth_headers

API = "/api/v1/import"


@pytest.fixture
def env(client, seeded, make_user):
    o = type("E", (), {})()
    o.db, o.client = seeded, client
    o.mgr, o.sales, o.wh = make_user("mgr", "manager"), make_user("seller", "sales"), make_user("wh", "warehouse")
    return o


def post(env, kind, text, dry=True, user=None):
    return env.client.post(f"{API}/{kind}", headers=auth_headers(user or env.mgr), json={"csv": text, "dry_run": dry})


def count(env, model):
    return env.db.scalar(select(func.count()).select_from(model))


MATERIALS = "name,unit,min_stock\nپارچه فاستونی,متر,۲۰\nآستر,متر,\nدکمه,عدد,100.5\n"


def test_dry_run_reports_without_writing(env):
    r = post(env, "materials", MATERIALS, dry=True)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["created"] == 3 and body["errors"] == [] and body["applied"] is False
    assert count(env, Material) == 0 and count(env, AuditLog) == 0 or not env.db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "material.create"))


def test_real_import_creates_records_with_audit_and_digit_normalization(env):
    r = post(env, "materials", MATERIALS, dry=False)
    assert r.json()["applied"] is True and r.json()["created"] == 3
    rows = {m.name: m for m in env.db.scalars(select(Material))}
    assert rows["پارچه فاستونی"].min_stock == Decimal("20") and rows["پارچه فاستونی"].unit == "متر"
    assert rows["آستر"].min_stock == 0 and rows["دکمه"].min_stock == Decimal("100.5")
    assert rows["دکمه"].created_by == env.mgr.id
    actions = [a.action for a in env.db.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert actions.count("material.create") == 3 and actions[-1] == "import.run"


def test_rerun_skips_existing_and_changes_nothing(env):
    post(env, "materials", MATERIALS, dry=False)
    before = count(env, AuditLog)
    r = post(env, "materials", MATERIALS.replace("۲۰", "999"), dry=False).json()
    assert r["created"] == 0 and r["skipped"] == 3 and r["applied"] is False and r["errors"] == []
    assert env.db.scalar(select(Material.min_stock).where(Material.name == "پارچه فاستونی")) == Decimal("20")
    assert count(env, AuditLog) == before


def test_any_error_blocks_everything_and_lists_each_row(env):
    bad = "name,unit,min_stock\nخوب,متر,1\n,متر,1\nمنفی,متر,-5\nخوب,متر,2\nبدون‌واحد,,3\n"
    r = post(env, "materials", bad, dry=False).json()
    assert r["applied"] is False and count(env, Material) == 0
    by_row = {e["row"]: e["message"] for e in r["errors"]}
    assert set(by_row) == {3, 4, 5, 6}
    assert "تکراری در فایل" in by_row[5] and "ردیف 2" in by_row[5]


def test_headers_persian_aliases_semicolon_delimiter_and_bom(env):
    text = "\ufeffنام;واحد;حداقل موجودی\nنخ;حلقه;۵\n"
    r = post(env, "materials", text, dry=False).json()
    assert r["created"] == 1 and env.db.scalar(select(Material.min_stock).where(Material.name == "نخ")) == 5


def test_file_level_errors(env, make_user):
    assert post(env, "materials", "name\nx\n").json()["code"] == "csv_missing_columns"
    assert post(env, "materials", "name,unit\n").json()["code"] == "csv_empty"
    assert post(env, "materials", "name,unit,name\na,b,c\n").json()["code"] == "csv_duplicate_columns"
    assert post(env, "materials", "name,unit\n" + "a,b\n" * 2001).json()["code"] == "csv_too_many_rows"
    assert post(env, "nothing", "a\n1\n").status_code == 403                       # manager مجوز کاربران ندارد
    admin = make_user("boss", "admin")
    assert post(env, "nothing", "a\n1\n", user=admin).status_code == 404


PRODUCTS = (
    "product_name,size,color,sku,description\n"
    "کت تک,52,مشکی,KT-52-BK,کت رسمی\n"
    "کت تک,54,مشکی,KT-54-BK,\n"
    "شلوار,۳۲,سرمه‌ای,SH-32-NV,\n"
)


def test_products_create_product_and_variants(env):
    r = post(env, "products", PRODUCTS, dry=False).json()
    assert r["created"] == 3 and r["applied"] is True
    coat = env.db.scalar(select(Product).where(Product.name == "کت تک"))
    assert coat.description == "کت رسمی"
    assert count(env, Product) == 2 and count(env, ProductVariant) == 3
    pants = env.db.scalar(select(ProductVariant).where(ProductVariant.sku == "SH-32-NV"))
    assert pants.size == "32"                                   # رقم فارسی به لاتین
    assert env.db.scalar(select(AuditLog).where(AuditLog.action == "product_variant.create"))


def test_products_sku_and_combo_conflicts(env):
    post(env, "products", PRODUCTS, dry=False)
    same = post(env, "products", "product_name,size,color,sku\nکت تک,52,مشکی,KT-52-BK\n", dry=False).json()
    assert same["skipped"] == 1 and same["created"] == 0 and same["errors"] == []
    clash = "product_name,size,color,sku\nشلوار,34,سرمه‌ای,KT-52-BK\nکت تک,52,مشکی,NEW-SKU\nکت تک,56,سفید,X1\nکت تک,58,سفید,X1\n"
    errs = {e["row"]: e["message"] for e in post(env, "products", clash, dry=False).json()["errors"]}
    assert "نوع دیگری" in errs[2] and "قبلاً ثبت" in errs[3] and "تکراری" in errs[5] and 4 not in errs
    assert count(env, ProductVariant) == 3                       # هیچ‌چیز اضافه نشد


def test_bom_requires_existing_products_and_materials(env):
    post(env, "materials", MATERIALS, dry=False)
    post(env, "products", PRODUCTS, dry=False)
    ok = "product_name,material_name,qty_per_unit,waste_percent\nکت تک,پارچه فاستونی,3.2,5\nکت تک,دکمه,6,\nشلوار,پارچه فاستونی,1.4,۳\n"
    r = post(env, "bom", ok, dry=False).json()
    assert r["created"] == 3 and r["applied"] is True
    item = env.db.scalar(select(BomItem).join(Product).where(Product.name == "شلوار"))
    assert item.qty_per_unit == Decimal("1.4") and item.waste_percent == Decimal("3")
    bad = "product_name,material_name,qty_per_unit\nنامعلوم,دکمه,1\nکت تک,نخ نامعلوم,1\nکت تک,آستر,0\nکت تک,آستر,1\nکت تک,آستر,2\nکت تک,دکمه,9\n"
    errs = {e["row"]: e["message"] for e in post(env, "bom", bad, dry=False).json()["errors"]}
    assert "محصول" in errs[2] and "ماده" in errs[3] and 4 in errs and "قبلاً در ردیف 5" in errs[6] and 7 not in errs
    assert count(env, BomItem) == 3


def test_customers_and_suppliers(env):
    text = "name,phone,address\nعلی رضایی,۰۹۱۲۱۲۳۴۵۶۷,تهران\nرضا احمدی,,\n"
    assert post(env, "customers", text, dry=False).json()["created"] == 2
    assert env.db.scalar(select(Customer.phone).where(Customer.name == "علی رضایی")) == "09121234567"
    assert post(env, "suppliers", "نام,تلفن\nبازار پارچه,021-123\n", dry=False).json()["created"] == 1
    assert count(env, Supplier) == 1
    bad = post(env, "customers", "name,phone\nx,abc\n").json()
    assert bad["errors"][0]["row"] == 2


def test_permissions_per_kind_and_template(env):
    assert post(env, "materials", MATERIALS, user=env.sales).status_code == 403     # sales مجوز ماده ندارد
    assert post(env, "products", PRODUCTS, user=env.wh).status_code == 403
    assert post(env, "customers", "name\nx\n", user=env.sales).status_code == 200   # sales مشتری می‌نویسد
    t = env.client.get(f"{API}/materials/template", headers=auth_headers(env.mgr)).json()
    assert t["csv"].startswith("name,unit,min_stock") and [c["name"] for c in t["columns"]] == ["name", "unit", "min_stock"]
    assert t["columns"][0]["required"] is True and t["columns"][2]["required"] is False
    assert env.client.get(f"{API}/bom/template", headers=auth_headers(env.wh)).status_code == 403
    assert env.client.get(f"{API}/materials/template").status_code == 401


OPENING = "material_name,qty,unit_cost\nپارچه فاستونی,۱۲۰.5,850000\nآستر,40,120000\n"


def test_opening_stock_creates_receipts_with_cost_and_audit(env):
    from app.models import MaterialMove
    from app.services import inventory

    post(env, "materials", MATERIALS, dry=False)
    r = post(env, "opening_stock", OPENING, dry=False, user=env.wh)
    assert r.status_code == 200 and r.json()["created"] == 2 and r.json()["applied"] is True, r.text
    cloth = env.db.scalar(select(Material).where(Material.name == "پارچه فاستونی"))
    assert inventory.stock_of(env.db, cloth.id) == Decimal("120.5")
    move = env.db.scalar(select(MaterialMove).where(MaterialMove.material_id == cloth.id))
    assert (move.type, move.ref_type, move.unit_cost, move.created_by) == ("receipt", "opening_balance", 850000, env.wh.id)
    actions = [a.action for a in env.db.scalars(select(AuditLog).order_by(AuditLog.id))]
    assert actions.count("stock.receipt") == 2 and actions[-1] == "import.run"


def test_opening_stock_is_not_double_counted_on_rerun_or_when_moves_exist(env):
    from app.services import inventory

    post(env, "materials", MATERIALS, dry=False)
    post(env, "opening_stock", OPENING, dry=False)
    again = post(env, "opening_stock", OPENING, dry=False).json()
    assert again["created"] == 0 and again["skipped"] == 2 and again["applied"] is False
    assert "حرکت انبار" in again["skipped_rows"][0]["message"]
    cloth = env.db.scalar(select(Material).where(Material.name == "پارچه فاستونی"))
    assert inventory.stock_of(env.db, cloth.id) == Decimal("120.5")


def test_opening_stock_validation_and_all_or_nothing(env):
    from app.models import MaterialMove

    post(env, "materials", MATERIALS, dry=False)
    bad = (
        "material_name,qty,unit_cost\nآستر,10,5000\nنامعلوم,1,1000\nدکمه,0,100\nدکمه,5,0\nدکمه,5,12.5\n"
        "پارچه فاستونی,3,100\nپارچه فاستونی,4,100\n"
    )
    r = post(env, "opening_stock", bad, dry=False).json()
    assert {e["row"] for e in r["errors"]} == {3, 4, 5, 6, 8}
    assert r["applied"] is False and count(env, MaterialMove) == 0


def test_opening_stock_permission_and_inactive_material(env):
    post(env, "materials", MATERIALS, dry=False)
    assert post(env, "opening_stock", OPENING, user=env.sales).status_code == 403
    env.db.scalar(select(Material).where(Material.name == "دکمه")).is_active = False
    env.db.flush()
    errs = post(env, "opening_stock", "material_name,qty,unit_cost\nدکمه,5,100\n").json()["errors"]
    assert "غیرفعال" in errs[0]["message"]

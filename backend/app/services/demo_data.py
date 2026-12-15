"""دادهٔ فرضی فارسی برای محیط توسعه و نمایش.

نقش‌ها، مجوزها و مراحل تولید را (در صورت نبود) می‌سازد، سپس مشتریان، کالا،
سفارش، انبار، خرید، تولید، مالی و بازاریابی را با نام‌ها و توضیح فارسی پر می‌کند.
اجرای دوباره چیزی را تکرار نمی‌کند.

اجرا:
    python -m app.services.demo_data

کاربران نمونه (همه با رمز Demo-pass-1):
    demo_manager, demo_sales, demo_warehouse, demo_production, demo_quality, demo_accountant
کاربر admin همچنان فقط از ADMIN_USERNAME / ADMIN_PASSWORD در .env ساخته می‌شود.
"""
from datetime import date, datetime, timezone
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import (
    AccountingPeriod,
    AiSuggestion,
    AuditLog,
    BomItem,
    Campaign,
    CostParam,
    Customer,
    FinancialEntry,
    Lead,
    Material,
    MaterialMove,
    MaterialReservation,
    Order,
    OrderItem,
    Product,
    ProductMove,
    ProductVariant,
    ProductionLog,
    ProductionRun,
    ProductionStep,
    PurchaseOrder,
    PurchaseOrderItem,
    PurchaseRequest,
    PurchaseRequestItem,
    QualityCheck,
    Quote,
    QuoteItem,
    Role,
    Supplier,
    User,
)
from app.services import seed
from app.services.costing import freeze

MARKER = "فروشگاه پوشاک آریا"
DEMO_PASSWORD = "Demo-pass-1"
WHEN = datetime(2026, 12, 10, 8, 30, tzinfo=timezone.utc)

DEMO_USERS: list[tuple[str, str, str]] = [
    ("demo_manager", "کامران نوری", "manager"),
    ("demo_sales", "سارا محمدی", "sales"),
    ("demo_warehouse", "رضا کریمی", "warehouse"),
    ("demo_production", "علی حسینی", "production"),
    ("demo_quality", "نرگس احمدی", "quality"),
    ("demo_accountant", "مهدی رضایی", "accountant"),
]


def _d(value: str) -> Decimal:
    return Decimal(value)


def _role_id(db: Session, name: str) -> int:
    return db.scalar(select(Role.id).where(Role.name == name))


def _steps(db: Session) -> dict[str, ProductionStep]:
    return {s.code: s for s in db.scalars(select(ProductionStep))}


def _seed_users(db: Session) -> dict[str, User]:
    users: dict[str, User] = {}
    for username, full_name, role_name in DEMO_USERS:
        existing = db.scalar(select(User).where(User.username == username))
        if existing is not None:
            users[role_name] = existing
            continue
        user = User(
            username=username,
            password_hash=hash_password(DEMO_PASSWORD),
            full_name=full_name,
            role_id=_role_id(db, role_name),
            is_active=True,
        )
        db.add(user)
        db.flush()
        users[role_name] = user
    return users


def _seed_parties(db: Session, sales_id: int) -> tuple[dict[str, Customer], dict[str, Supplier]]:
    customers = {
        "aria": Customer(name="فروشگاه پوشاک آریا", phone="02188771234", address="تهران، خیابان جمهوری، پاساژ علاءالدین، طبقهٔ دوم، پلاک ۱۸", created_by=sales_id),
        "sepehr": Customer(name="بوتیک مردانه سپهر", phone="03136224567", address="اصفهان، خیابان چهارباغ بالا، نبش کوچهٔ گلستان", created_by=sales_id),
        "pakhsh": Customer(name="شرکت پخش پوشش پارس", phone="02144667890", address="کرج، مهرشهر، بلوار شهرداری، انبار مرکزی پخش پوشش", created_by=sales_id),
        "nima": Customer(name="فروشگاه آنلاین نیما", phone="09121234567", address="تهران، شهرک غرب، خیابان ایران‌زمین، پلاک ۴۲", created_by=sales_id),
        "rad": Customer(name="مزون کت‌وشلوار راد", phone="02122229876", address="تهران، خیابان ولیعصر، بالاتر از پارک ساعی، پلاک ۱۱۰۲", created_by=sales_id),
    }
    suppliers = {
        "alborz": Supplier(name="نساجی البرز", phone="02634221100", address="کرج، شهرک صنعتی بهارستان، خیابان نساجان، سولهٔ ۱۲", created_by=sales_id),
        "yaragh": Supplier(name="دکمه و یراق ممتاز", phone="02155667788", address="تهران، بازار بزرگ، سرای حاج حسن، دالان سوم", created_by=sales_id),
        "nakh": Supplier(name="نخ و زیپ تهران", phone="02133990011", address="تهران، خیابان مولوی، پاساژ قائم، طبقهٔ همکف", created_by=sales_id),
        "sepid": Supplier(name="کارتن‌سازی سپید", phone="02166004321", address="تهران، جادهٔ قدیم کرج، شهرک صنعتی چهاردانگه", created_by=sales_id),
    }
    db.add_all([*customers.values(), *suppliers.values()])
    db.flush()
    return customers, suppliers


def _seed_catalog(db: Session, sales_id: int) -> tuple[dict[str, Material], dict[str, Product], dict[str, ProductVariant]]:
    materials = {
        "cotton": Material(name="پارچه کتان سرمه‌ای", unit="متر", min_stock=_d("40"), created_by=sales_id),
        "wool": Material(name="پارچه فاستونی طوسی", unit="متر", min_stock=_d("30"), created_by=sales_id),
        "velvet": Material(name="پارچه مخمل یشمی", unit="متر", min_stock=_d("20"), created_by=sales_id),
        "lining": Material(name="آستر مشکی", unit="متر", min_stock=_d("25"), created_by=sales_id),
        "button": Material(name="دکمه چهارسوراخ مشکی", unit="عدد", min_stock=_d("200"), created_by=sales_id),
        "zipper": Material(name="زیپ فلزی ۲۰ سانتی", unit="عدد", min_stock=_d("40"), created_by=sales_id),
        "thread": Material(name="نخ پلی‌استر مشکی", unit="قرقره", min_stock=_d("10"), created_by=sales_id),
        "box": Material(name="جعبه کت و شلوار", unit="عدد", min_stock=_d("20"), created_by=sales_id),
    }
    products = {
        "shirt": Product(name="پیراهن مردانه آکسفورد", description="پیراهن آستین‌بلند یقهٔ دکمه، مناسب فروش فروشگاهی و سفارش عمده.", created_by=sales_id),
        "pants": Product(name="شلوار فاستونی رسمی", description="شلوار راسته با زیپ فلزی، برای ست رسمی مردانه.", created_by=sales_id),
        "coat": Product(name="کت تک مردانه", description="کت تک دو دکمه با آستر کامل؛ دوخت کارگاه مان‌ویر.", created_by=sales_id),
        "vest": Product(name="جلیقه مخمل", description="جلیقهٔ یقه هفت، پارچهٔ مخمل، مناسب سفارش مزون.", created_by=sales_id),
    }
    db.add_all([*materials.values(), *products.values()])
    db.flush()

    variants = {
        "shirt_m_white": ProductVariant(product_id=products["shirt"].id, size="M", color="سفید", sku="MW-SHIRT-M-WHT", created_by=sales_id),
        "shirt_l_blue": ProductVariant(product_id=products["shirt"].id, size="L", color="آبی روشن", sku="MW-SHIRT-L-BLU", created_by=sales_id),
        "pants_34_grey": ProductVariant(product_id=products["pants"].id, size="۳۴", color="طوسی", sku="MW-PANT-34-GRY", created_by=sales_id),
        "pants_36_navy": ProductVariant(product_id=products["pants"].id, size="۳۶", color="سرمه‌ای", sku="MW-PANT-36-NVY", created_by=sales_id),
        "coat_50_navy": ProductVariant(product_id=products["coat"].id, size="۵۰", color="سرمه‌ای", sku="MW-COAT-50-NVY", created_by=sales_id),
        "coat_52_charcoal": ProductVariant(product_id=products["coat"].id, size="۵۲", color="ذغالی", sku="MW-COAT-52-CHR", created_by=sales_id),
        "vest_l_green": ProductVariant(product_id=products["vest"].id, size="L", color="یشمی", sku="MW-VEST-L-GRN", created_by=sales_id),
    }
    db.add_all(variants.values())

    boms = [
        BomItem(product_id=products["shirt"].id, material_id=materials["cotton"].id, qty_per_unit=_d("1.6000"), waste_percent=_d("5"), created_by=sales_id),
        BomItem(product_id=products["shirt"].id, material_id=materials["button"].id, qty_per_unit=_d("8"), waste_percent=_d("2"), created_by=sales_id),
        BomItem(product_id=products["shirt"].id, material_id=materials["thread"].id, qty_per_unit=_d("0.1500"), waste_percent=_d("0"), created_by=sales_id),
        BomItem(product_id=products["pants"].id, material_id=materials["wool"].id, qty_per_unit=_d("1.4000"), waste_percent=_d("6"), created_by=sales_id),
        BomItem(product_id=products["pants"].id, material_id=materials["zipper"].id, qty_per_unit=_d("1"), waste_percent=_d("1"), created_by=sales_id),
        BomItem(product_id=products["pants"].id, material_id=materials["thread"].id, qty_per_unit=_d("0.1200"), waste_percent=_d("0"), created_by=sales_id),
        BomItem(product_id=products["coat"].id, material_id=materials["wool"].id, qty_per_unit=_d("2.2000"), waste_percent=_d("8"), created_by=sales_id),
        BomItem(product_id=products["coat"].id, material_id=materials["lining"].id, qty_per_unit=_d("1.5000"), waste_percent=_d("4"), created_by=sales_id),
        BomItem(product_id=products["coat"].id, material_id=materials["button"].id, qty_per_unit=_d("6"), waste_percent=_d("0"), created_by=sales_id),
        BomItem(product_id=products["coat"].id, material_id=materials["thread"].id, qty_per_unit=_d("0.2000"), waste_percent=_d("0"), created_by=sales_id),
        BomItem(product_id=products["vest"].id, material_id=materials["velvet"].id, qty_per_unit=_d("0.9000"), waste_percent=_d("7"), created_by=sales_id),
        BomItem(product_id=products["vest"].id, material_id=materials["lining"].id, qty_per_unit=_d("0.7000"), waste_percent=_d("3"), created_by=sales_id),
        BomItem(product_id=products["vest"].id, material_id=materials["button"].id, qty_per_unit=_d("4"), waste_percent=_d("0"), created_by=sales_id),
    ]
    db.add_all(boms)
    db.flush()
    return materials, products, variants


def _order(
    db: Session, *, customer: Customer, status: str, due: date | None, note: str,
    sales_id: int, approver_id: int | None, items: list[tuple[ProductVariant, int, int]],
    delivered_at: datetime | None = None,
) -> Order:
    order = Order(
        customer_id=customer.id,
        status=status,
        due_date=due,
        total_price=sum(qty * price for _, qty, price in items),
        price_approved_by=approver_id,
        price_approved_at=WHEN if approver_id else None,
        delivered_at=delivered_at,
        note=note,
        created_by=sales_id,
    )
    db.add(order)
    db.flush()
    db.add_all(
        OrderItem(order_id=order.id, variant_id=variant.id, qty=qty, unit_price=price, created_by=sales_id)
        for variant, qty, price in items
    )
    db.flush()
    return order


def _seed_orders(db: Session, customers: dict[str, Customer], variants: dict[str, ProductVariant], sales_id: int, manager_id: int) -> dict[str, Order]:
    orders = {
        "draft": _order(
            db, customer=customers["aria"], status="draft", due=date(2026, 12, 28),
            note="پیش‌نویس سفارش ویترین نوروزی؛ قیمت هنوز تأیید نشده است.",
            sales_id=sales_id, approver_id=None,
            items=[(variants["shirt_m_white"], 10, 8_900_000), (variants["shirt_l_blue"], 6, 8_900_000)],
        ),
        "approved": _order(
            db, customer=customers["sepehr"], status="approved", due=date(2026, 12, 30),
            note="سفارش عمدهٔ شلوار رسمی برای شعبهٔ چهارباغ. تحویل قبل از پایان آذر.",
            sales_id=sales_id, approver_id=manager_id,
            items=[(variants["pants_34_grey"], 12, 12_500_000), (variants["pants_36_navy"], 8, 12_800_000)],
        ),
        "waiting": _order(
            db, customer=customers["pakhsh"], status="waiting_purchase", due=date(2027, 1, 15),
            note="پارچهٔ مخمل یشمی در انبار نیست؛ تا رسیدن خرید، تولید شروع نمی‌شود.",
            sales_id=sales_id, approver_id=manager_id,
            items=[(variants["vest_l_green"], 40, 6_400_000)],
        ),
        "production": _order(
            db, customer=customers["nima"], status="in_production", due=date(2026, 12, 22),
            note="سفارش فروش آنلاین؛ برش تمام شده و دوخت در حال انجام است.",
            sales_id=sales_id, approver_id=manager_id,
            items=[(variants["shirt_m_white"], 12, 9_200_000)],
        ),
        "delivered": _order(
            db, customer=customers["rad"], status="delivered", due=date(2026, 12, 8),
            note="هشت دست کت تک سرمه‌ای تحویل مزون راد شد.",
            sales_id=sales_id, approver_id=manager_id,
            items=[(variants["coat_50_navy"], 8, 28_000_000)],
            delivered_at=datetime(2026, 12, 8, 14, 0, tzinfo=timezone.utc),
        ),
    }
    return orders


def _receipt(db: Session, material: Material, qty: str, unit_cost: int, warehouse_id: int, ref_type: str | None = None, ref_id: int | None = None) -> None:
    db.add(MaterialMove(
        material_id=material.id, qty=_d(qty), type="receipt", ref_type=ref_type, ref_id=ref_id,
        unit_cost=unit_cost, created_by=warehouse_id,
    ))


def _seed_stock_and_production(
    db: Session,
    materials: dict[str, Material],
    variants: dict[str, ProductVariant],
    orders: dict[str, Order],
    suppliers: dict[str, Supplier],
    users: dict[str, User],
) -> None:
    warehouse_id = users["warehouse"].id
    cotton_request = PurchaseRequest(order_id=None, status="received", created_by=warehouse_id)
    db.add(cotton_request)
    db.flush()
    db.add(PurchaseRequestItem(request_id=cotton_request.id, material_id=materials["cotton"].id, qty=_d("120"), created_by=warehouse_id))
    cotton_po = PurchaseOrder(
        request_id=cotton_request.id, supplier_id=suppliers["alborz"].id, status="received",
        approved_by=users["manager"].id, approved_at=WHEN, created_by=users["manager"].id,
    )
    db.add(cotton_po)
    db.flush()
    db.add(PurchaseOrderItem(
        purchase_order_id=cotton_po.id, material_id=materials["cotton"].id, qty=_d("120"),
        unit_price=850_000, received_qty=_d("120"), created_by=warehouse_id,
    ))
    db.flush()
    _receipt(db, materials["cotton"], "120", 850_000, warehouse_id, "purchase_order", cotton_po.id)

    velvet_request = PurchaseRequest(order_id=orders["waiting"].id, status="approved", created_by=users["manager"].id)
    db.add(velvet_request)
    db.flush()
    db.add(PurchaseRequestItem(request_id=velvet_request.id, material_id=materials["velvet"].id, qty=_d("40"), created_by=warehouse_id))
    velvet_po = PurchaseOrder(
        request_id=velvet_request.id, supplier_id=suppliers["alborz"].id, status="approved",
        approved_by=users["manager"].id, approved_at=WHEN, created_by=users["manager"].id,
    )
    db.add(velvet_po)
    db.flush()
    db.add(PurchaseOrderItem(
        purchase_order_id=velvet_po.id, material_id=materials["velvet"].id, qty=_d("40"),
        unit_price=1_450_000, received_qty=_d("0"), created_by=warehouse_id,
    ))

    _receipt(db, materials["wool"], "80", 2_400_000, warehouse_id)
    _receipt(db, materials["lining"], "150", 320_000, warehouse_id)
    _receipt(db, materials["button"], "2000", 18_000, warehouse_id)
    _receipt(db, materials["zipper"], "400", 95_000, warehouse_id)
    _receipt(db, materials["thread"], "80", 75_000, warehouse_id)
    _receipt(db, materials["box"], "100", 45_000, warehouse_id)
    db.flush()

    # حوالهٔ مواد کت تحویل‌شده: ۲.۲ متر فاستونی، ۱.۵ متر آستر، ۶ دکمه، ۰.۲ قرقره نخ، ضربدر ۸ دست
    coat = orders["delivered"]
    for material, qty in (
        (materials["wool"], "-17.600"),
        (materials["lining"], "-12.000"),
        (materials["button"], "-48"),
        (materials["thread"], "-1.600"),
    ):
        db.add(MaterialMove(
            material_id=material.id, qty=_d(qty), type="issue", ref_type="order", ref_id=coat.id, created_by=warehouse_id,
        ))

    # رزرو پارچهٔ پیراهنی که هنوز حواله نشده است (۱۲ دست × ۱.۶ متر)
    db.add(MaterialReservation(
        order_id=orders["production"].id, material_id=materials["cotton"].id, qty=_d("19.200"), created_by=warehouse_id,
    ))
    db.flush()

    steps = _steps(db)
    operator_id = users["production"].id
    finished = ProductionRun(order_id=coat.id, status="completed", created_by=operator_id)
    running = ProductionRun(order_id=orders["production"].id, status="in_progress", created_by=operator_id)
    db.add_all([finished, running])
    db.flush()

    for code in ("cutting", "sewing", "ironing", "qc", "packaging"):
        db.add(ProductionLog(
            run_id=finished.id, step_id=steps[code].id, good_qty=8, defective_qty=0, scrap_qty=0,
            operator_id=operator_id, at=WHEN, created_by=operator_id,
        ))
    db.add(ProductionLog(
        run_id=running.id, step_id=steps["cutting"].id, good_qty=12, defective_qty=0, scrap_qty=0,
        operator_id=operator_id, at=WHEN, created_by=operator_id,
    ))
    db.add(ProductionLog(
        run_id=running.id, step_id=steps["sewing"].id, good_qty=6, defective_qty=1, scrap_qty=0,
        operator_id=operator_id, at=WHEN, created_by=operator_id,
    ))
    check = QualityCheck(
        run_id=finished.id, result="pass", reason="درز، قد آستین و اندازهٔ یقه مطابق نمونهٔ تأییدشده بود.",
        decision="accept", decided_by=users["quality"].id, created_by=users["quality"].id,
    )
    db.add(check)
    db.flush()

    db.add(ProductMove(
        variant_id=variants["coat_50_navy"].id, qty=8, type="production_in",
        ref_type="production_run", ref_id=finished.id, created_by=operator_id,
    ))
    db.add(ProductMove(
        variant_id=variants["coat_50_navy"].id, qty=-8, type="delivery",
        ref_type="order", ref_id=coat.id, created_by=warehouse_id,
    ))
    # دو دست کت ذغالی آماده در قفسه، جدا از سفارش تحویل‌شده
    db.add(ProductMove(
        variant_id=variants["coat_52_charcoal"].id, qty=2, type="adjust", created_by=warehouse_id,
    ))
    db.flush()


def _seed_finance(db: Session, orders: dict[str, Order], customers: dict[str, Customer], suppliers: dict[str, Supplier], users: dict[str, User]) -> None:
    accountant_id = users["accountant"].id
    steps = _steps(db)
    # نرخ‌های موجود را عوض نمی‌کنیم؛ فقط جای خالی پر می‌شود.
    have_steps = set(db.scalars(select(CostParam.step_id).where(CostParam.kind == "labor_rate")))
    rates = {"cutting": 180_000, "sewing": 450_000, "ironing": 80_000, "qc": 60_000, "packaging": 40_000}
    for code, amount in rates.items():
        if steps[code].id not in have_steps:
            db.add(CostParam(kind="labor_rate", step_id=steps[code].id, amount=amount, created_by=users["manager"].id))
    if db.scalar(select(CostParam.id).where(CostParam.kind == "overhead_percent")) is None:
        db.add(CostParam(kind="overhead_percent", percent=_d("18"), base="labor", created_by=users["manager"].id))
    occupied = list(db.execute(select(AccountingPeriod.start_date, AccountingPeriod.end_date)))
    for start, end, status in (
        (date(2026, 11, 1), date(2026, 11, 30), "closed"),
        (date(2026, 12, 1), date(2026, 12, 31), "open"),
    ):
        if any(start <= row.end_date and row.start_date <= end for row in occupied):
            continue
        db.add(AccountingPeriod(start_date=start, end_date=end, status=status, created_by=accountant_id))
    coat = orders["delivered"]
    entries = [
        FinancialEntry(
            type="income", amount=224_000_000, entry_date=date(2026, 12, 8), status="approved",
            description="فروش هشت دست کت تک سرمه‌ای به مزون کت‌وشلوار راد",
            order_id=coat.id, customer_id=customers["rad"].id, approved_by=accountant_id, created_by=accountant_id,
        ),
        FinancialEntry(
            type="receipt", amount=100_000_000, entry_date=date(2026, 12, 9), status="approved",
            description="دریافت بخشی از مطالبات مزون راد، واریز به حساب جاری",
            customer_id=customers["rad"].id, order_id=coat.id, approved_by=accountant_id, created_by=accountant_id,
        ),
        FinancialEntry(
            type="expense", amount=102_000_000, entry_date=date(2026, 12, 2), status="approved",
            description="خرید ۱۲۰ متر پارچه کتان سرمه‌ای از نساجی البرز",
            supplier_id=suppliers["alborz"].id, approved_by=accountant_id, created_by=accountant_id,
        ),
        FinancialEntry(
            type="payment", amount=50_000_000, entry_date=date(2026, 12, 5), status="approved",
            description="پرداخت علی‌الحساب به نساجی البرز بابت پارچهٔ کتان",
            supplier_id=suppliers["alborz"].id, approved_by=users["manager"].id, created_by=accountant_id,
        ),
        FinancialEntry(
            type="expense", amount=3_500_000, entry_date=date(2026, 12, 12), status="draft",
            description="کرایهٔ حمل پارچه از کرج به کارگاه — هنوز تأیید نشده",
            supplier_id=suppliers["alborz"].id, created_by=accountant_id,
        ),
    ]
    db.add_all(entries)
    db.flush()
    freeze(db, users["accountant"], None, coat.id)


def _seed_marketing(db: Session, customers: dict[str, Customer], variants: dict[str, ProductVariant], users: dict[str, User]) -> None:
    sales_id = users["sales"].id
    leads = {
        "nikan": Lead(source="اینستاگرام", contact="فروشگاه پوشاک نیکان — ۰۹۱۲۱۱۱۲۲۳۳", status="following", created_by=sales_id),
        "fair": Lead(source="نمایشگاه پوشاک تهران", contact="آقای کاظمی، غرفهٔ B14", status="quoted", created_by=sales_id),
        "rad": Lead(source="معرفی مشتری", contact="مزون کت‌وشلوار راد — خانم راد", status="converted", created_by=sales_id),
        "site": Lead(source="وب‌سایت", contact="درخواست بی‌نام از فرم تماس سایت", status="lost", created_by=sales_id),
    }
    db.add_all(leads.values())
    db.flush()

    quote_fair = Quote(lead_id=leads["fair"].id, total=0, status="sent", created_by=sales_id)
    quote_rad = Quote(lead_id=leads["rad"].id, customer_id=customers["rad"].id, total=0, status="converted", created_by=sales_id)
    db.add_all([quote_fair, quote_rad])
    db.flush()
    fair_items = [
        (variants["coat_50_navy"], 5, 27_500_000),
        (variants["pants_34_grey"], 5, 12_200_000),
    ]
    rad_items = [(variants["coat_50_navy"], 8, 28_000_000)]
    db.add_all(
        QuoteItem(quote_id=quote_fair.id, variant_id=v.id, qty=q, unit_price=p, created_by=sales_id) for v, q, p in fair_items
    )
    db.add_all(
        QuoteItem(quote_id=quote_rad.id, variant_id=v.id, qty=q, unit_price=p, created_by=sales_id) for v, q, p in rad_items
    )
    quote_fair.total = sum(q * p for _, q, p in fair_items)
    quote_rad.total = sum(q * p for _, q, p in rad_items)

    db.add_all([
        Campaign(
            content="زمستان امسال کت تک سرمه‌ای مان‌ویر با دوخت اختصاصی آمادهٔ سفارش عمده است. برای پیش‌فاکتور تا پایان آذر با واحد فروش هماهنگ کنید.",
            status="approved", approved_by=users["manager"].id, created_by=sales_id,
        ),
        Campaign(
            content="پیش‌نویس پیامک: شلوار فاستونی رسمی در سایزهای ۳۲ تا ۳۶ موجود شد. پاسخ این پیام برای دریافت پیش‌فاکتور کافی است.",
            status="draft", created_by=sales_id,
        ),
    ])
    db.add(AiSuggestion(
        kind="reorder", status="proposed", model="demo",
        payload={
            "title": "پیشنهاد خرید پارچه مخمل یشمی",
            "message": "موجودی پارچه مخمل یشمی صفر است، حداقل موجودی ۲۰ متر است و سفارش جلیقهٔ شرکت پخش پوشش پارس منتظر همین پارچه مانده.",
        },
        evidence=[{"material": "پارچه مخمل یشمی", "on_hand": 0, "min_stock": 20, "open_order": "جلیقه مخمل، ۴۰ عدد"}],
        created_by=users["manager"].id,
    ))
    db.add(AuditLog(
        user_id=sales_id, action="order.create", entity="order", entity_id=None,
        before=None, after={"customer": "مزون کت‌وشلوار راد", "note": "ثبت سفارش نمونهٔ کت تک"},
        result="ok", ip="127.0.0.1",
    ))
    db.flush()


def run_demo(db: Session) -> dict:
    """دادهٔ فرضی را فقط یک‌بار می‌سازد. True در created یعنی این اجرا ردیف جدید ساخته است."""
    seed.seed_roles_and_permissions(db)
    seed.seed_production_steps(db)
    if db.scalar(select(Customer.id).where(Customer.name == MARKER)):
        db.commit()
        return {"created": False}

    users = _seed_users(db)
    customers, suppliers = _seed_parties(db, users["sales"].id)
    materials, _products, variants = _seed_catalog(db, users["sales"].id)
    orders = _seed_orders(db, customers, variants, users["sales"].id, users["manager"].id)
    _seed_stock_and_production(db, materials, variants, orders, suppliers, users)
    _seed_finance(db, orders, customers, suppliers, users)
    _seed_marketing(db, customers, variants, users)
    db.commit()
    return {
        "created": True,
        "users": len(DEMO_USERS),
        "customers": len(customers),
        "orders": len(orders),
    }


def main() -> None:
    from app.core.db import engine

    with Session(engine) as db:
        seed.run_seed(db, settings.admin_username, settings.admin_password)
        result = run_demo(db)
        if result["created"]:
            customers = db.scalar(select(func.count()).select_from(Customer))
            orders = db.scalar(select(func.count()).select_from(Order))
            print(f"دادهٔ فرضی ساخته شد: {customers} مشتری، {orders} سفارش و کاربران نمونه.")
            print(f"ورود کاربران نمونه با رمز {DEMO_PASSWORD}")
        else:
            print("دادهٔ فرضی از قبل وجود دارد؛ چیزی اضافه نشد.")


if __name__ == "__main__":
    main()

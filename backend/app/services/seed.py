"""داده اولیه: نقش‌ها، مجوزها، مراحل تولید و کاربر admin.

idempotent است: اجرای چندباره چیزی را تکرار نمی‌کند و داده موجود را تغییر نمی‌دهد.
اجرا:  python -m app.services.seed
"""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import Permission, ProductionStep, Role, RolePermission, User

# کد مجوزها: resource:action برای عمومی‌ها؛ کدهای HITL دقیقاً مطابق جدول بخش ۴ spec
PERMISSIONS: dict[str, str] = {
    "user:manage": "مدیریت کاربران و نقش‌ها",
    "audit:read": "مشاهده لاگ ممیزی",
    "dashboard:read": "مشاهده داشبورد",
    "customer:read": "مشاهده مشتریان",
    "customer:write": "ثبت و ویرایش مشتریان",
    "supplier:read": "مشاهده تأمین‌کنندگان",
    "supplier:write": "ثبت و ویرایش تأمین‌کنندگان",
    "product:read": "مشاهده محصولات و BOM",
    "product:write": "ثبت و ویرایش محصولات و BOM",
    "material:read": "مشاهده مواد اولیه",
    "material:write": "ثبت و ویرایش مواد اولیه",
    "order:read": "مشاهده سفارش‌ها",
    "order:create": "ثبت سفارش",
    "order:update": "ویرایش سفارش",
    "order:cancel": "لغو سفارش",
    "order:allocate": "تخصیص مواد به سفارش",
    "order:deliver": "تحویل سفارش",
    "stock:read": "مشاهده موجودی و حرکات انبار",
    "stock:receipt": "ثبت رسید انبار",
    "stock:issue": "ثبت حواله انبار",
    "stock:adjust": "ثبت اصلاح موجودی",
    "purchase:read": "مشاهده خرید",
    "purchase:request": "ثبت درخواست خرید",
    "purchase:receive": "دریافت کالای خرید",
    "production:read": "مشاهده تولید",
    "production:log": "ثبت نتیجه تولید",
    "quality:check": "ثبت کنترل کیفیت و پیشنهاد تصمیم",
    "finance:read": "مشاهده اسناد مالی",
    "finance:entry": "ثبت سند مالی",
    "lead:manage": "مدیریت سرنخ‌ها",
    "quote:manage": "مدیریت پیش‌فاکتورها",
    "campaign:manage": "تهیه پیش‌نویس کمپین",
    "report:sales": "گزارش فروش",
    "report:production": "گزارش تولید",
    "report:inventory": "گزارش انبار",
    "report:finance": "گزارش مالی",
    "ai:use": "استفاده از دستیار هوشمند",
    # عملیات نیازمند تأیید انسان (HITL)
    "price.approve": "تأیید قیمت نهایی، تخفیف و تعهد زمان تحویل",
    "purchase.approve": "تأیید سفارش خرید و انتخاب تأمین‌کننده",
    "schedule.change": "تغییر اولویت تولید و جابه‌جایی تحویل",
    "quality.decide": "تصمیم نهایی کیفیت و تکلیف کالای معیوب",
    "finance.pay": "ثبت پرداخت",
    "finance.amend": "اصلاح سند مالی",
    "finance.close_period": "بستن دوره حسابداری",
    "costing:edit": "ویرایش پارامترهای بهای تمام‌شده",
    "marketing.send": "تأیید محتوای تبلیغاتی و ارسال پیام",
    "sensitive.void": "ابطال سند",
    "sensitive.stock_adjust": "تغییر دستی موجودی",
    "sensitive.payment": "ثبت پرداخت حساس",
}

ROLES: dict[str, str] = {
    "admin": "مدیر سیستم",
    "manager": "مدیر",
    "sales": "فروش",
    "warehouse": "انبار",
    "production": "تولید",
    "quality": "کنترل کیفیت",
    "accountant": "حسابدار",
}

_ALL = set(PERMISSIONS)
ROLE_PERMISSIONS: dict[str, set[str]] = {
    "admin": _ALL,
    "manager": _ALL - {"user:manage"},
    "sales": {
        "dashboard:read", "customer:read", "customer:write", "product:read", "order:read",
        "order:create", "order:update", "lead:manage", "quote:manage", "report:sales",
    },
    "warehouse": {
        "material:read", "order:read", "stock:read", "stock:receipt", "stock:issue",
        "purchase:read", "purchase:receive", "supplier:read",
    },
    "production": {"order:read", "product:read", "production:read", "production:log"},
    "quality": {"order:read", "production:read", "quality:check"},
    "accountant": {
        "dashboard:read", "customer:read", "supplier:read", "order:read", "finance:read",
        "finance:entry", "report:finance",
    },
}

PRODUCTION_STEPS: list[tuple[str, str, int]] = [
    ("cutting", "برش", 1),
    ("sewing", "دوخت", 2),
    ("ironing", "اتو", 3),
    ("qc", "کنترل کیفیت", 4),
    ("packaging", "بسته‌بندی", 5),
]


def seed_roles_and_permissions(db: Session) -> None:
    perms = {p.code: p for p in db.scalars(select(Permission))}
    for code, desc in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=desc)
            db.add(perms[code])
    roles = {r.name: r for r in db.scalars(select(Role))}
    for name, desc in ROLES.items():
        if name not in roles:
            roles[name] = Role(name=name, description=desc)
            db.add(roles[name])
    db.flush()

    existing = {(rp.role_id, rp.permission_id) for rp in db.scalars(select(RolePermission))}
    for role_name, codes in ROLE_PERMISSIONS.items():
        for code in sorted(codes):
            key = (roles[role_name].id, perms[code].id)
            if key not in existing:
                db.add(RolePermission(role_id=key[0], permission_id=key[1]))
                existing.add(key)
    db.flush()


def seed_production_steps(db: Session) -> None:
    have = set(db.scalars(select(ProductionStep.code)))
    for code, name, seq in PRODUCTION_STEPS:
        if code not in have:
            db.add(ProductionStep(code=code, name=name, seq=seq))
    db.flush()


def seed_admin(db: Session, username: str, password: str) -> bool:
    """کاربر admin را فقط اگر وجود نداشته باشد می‌سازد؛ True یعنی ساخته شد."""
    if not username or not password:
        return False
    if db.scalar(select(User).where(User.username == username)):
        return False
    admin_role = db.scalar(select(Role).where(Role.name == "admin"))
    db.add(
        User(
            username=username,
            password_hash=hash_password(password),
            full_name="مدیر سیستم",
            role_id=admin_role.id,
            is_active=True,
        )
    )
    db.flush()
    return True


def run_seed(db: Session, admin_username: str = "", admin_password: str = "") -> dict:
    seed_roles_and_permissions(db)
    seed_production_steps(db)
    admin_created = seed_admin(db, admin_username, admin_password)
    db.commit()
    return {"admin_created": admin_created, "admin_configured": bool(admin_username and admin_password)}


def main() -> None:
    from app.core.db import engine

    with Session(engine) as db:
        result = run_seed(db, settings.admin_username, settings.admin_password)
    if not result["admin_configured"]:
        print("هشدار: ADMIN_USERNAME و ADMIN_PASSWORD در .env تنظیم نشده؛ کاربر admin ساخته نشد.")
    elif result["admin_created"]:
        print("کاربر admin ساخته شد.")
    else:
        print("کاربر admin از قبل وجود دارد؛ تغییری داده نشد.")
    print("seed کامل شد.")


if __name__ == "__main__":
    main()

# manwear — سامانه هوشمند تولیدی لباس مردانه

## اجرا
```bash
cp .env.example .env      # سپس مقادیر CHANGE_ME را عوض کنید (رمز دیتابیس در دو جا یکسان باشد)
docker compose up --build
```
- رابط کاربری: http://localhost
- سلامت API: http://localhost/api/v1/health

## مهاجرت و داده اولیه
در `.env` مقدار `ADMIN_USERNAME` و `ADMIN_PASSWORD` را بگذارید، سپس:
```bash
docker compose exec api alembic upgrade head
docker compose exec api python -m app.services.seed   # قابل اجرای مکرر
```

## تست بک‌اند
```bash
cd backend && pip install -r requirements.txt && pytest
```
تست‌های دیتابیس یک دیتابیس موقت روی PostgreSQL (طبق `TEST_DATABASE_URL` یا `DATABASE_URL`) می‌سازند و بعد حذفش می‌کنند؛ اگر سرور در دسترس نباشد skip می‌شوند. داخل Docker: `docker compose exec api pytest`.

مشخصات کامل در `spec.md`.

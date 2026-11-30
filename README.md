# manwear — سامانه هوشمند تولیدی لباس مردانه

## اجرا
```bash
cp .env.example .env      # سپس مقادیر CHANGE_ME را عوض کنید (رمز دیتابیس در دو جا یکسان باشد)
docker compose up --build
```
- رابط کاربری: http://localhost
- سلامت API: http://localhost/api/v1/health

## تست بک‌اند
```bash
cd backend && pip install -r requirements.txt && pytest
```

مشخصات کامل در `spec.md`.

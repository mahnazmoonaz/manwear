# استقرار روی سرور (Ubuntu 22.04/24.04 + Docker)

در مثال‌ها دامنه `app.example.ir` و ایمیل `you@example.com` است؛ با مقدار خودت عوض کن.

## ۰. پیش‌نیاز
- یک سرور اوبونتو با دسترسی sudo (حداقل ۲ گیگ RAM)
- یک دامنه یا زیردامنه که رکورد **A** آن به IP سرور اشاره کند (اول این را بزن؛ انتشار DNS گاهی چند دقیقه طول می‌کشد)

## ۱. آماده‌سازی سرور
```bash
sudo apt update && sudo apt -y upgrade
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER      # بعد از این یک‌بار خارج و دوباره وارد شو
sudo apt -y install git ufw
sudo ufw allow OpenSSH && sudo ufw allow 80/tcp && sudo ufw allow 443/tcp && sudo ufw --force enable
```
فقط پورت‌های SSH، ۸۰ و ۴۴۳ باز می‌مانند. دیتابیس و API از بیرون در دسترس نیستند.

## ۲. گرفتن پروژه و تنظیم `.env`
```bash
git clone <آدرس-مخزن-گیت> manwear && cd manwear
cp .env.example .env
nano .env
```
مقادیر زیر را **حتماً** عوض کن:

| متغیر | مقدار |
|---|---|
| `APP_ENV` | `production` |
| `JWT_SECRET` | خروجی `openssl rand -hex 32` |
| `POSTGRES_PASSWORD` | رمز تصادفی قوی (`openssl rand -hex 16`) |
| `DATABASE_URL` | همان رمز بالا را داخل آدرس بگذار: `postgresql+psycopg://manwear:<رمز>@db:5432/manwear` |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD` | نام و رمز قوی admin اول |
| `TRUST_PROXY` | `true` |
| `CORS_ORIGINS` | خالی بگذار |

اگر `JWT_SECRET` یا رمز دیتابیس ضعیف بماند، API در حالت production بالا نمی‌آید (عمداً).
فایل `.env` را هرگز در گیت نگذار و از آن یک نسخه امن (مثلاً در password manager) نگه دار.

## ۳. گرفتن گواهی HTTPS
```bash
./scripts/init-cert.sh app.example.ir you@example.com
```
پورت ۸۰ باید آزاد باشد (هنوز چیزی بالا نیامده). گواهی در `certbot/conf` ذخیره می‌شود.

## ۴. بالا آوردن سامانه
```bash
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose exec api alembic upgrade head
docker compose exec api python -m app.services.seed
```
سپس `https://app.example.ir` را باز کن و با admin وارد شو. بعد از اولین ورود، یک کاربر مدیر (manager) بساز و از admin فقط برای مدیریت کاربران استفاده کن.

> از این به بعد همیشه دو فایل compose را با هم بده. برای کوتاه‌تر شدن می‌توانی در `~/.bashrc` بنویسی:
> `alias mw='docker compose -f docker-compose.yml -f docker-compose.prod.yml'`

## ۵. پشتیبان‌گیری روزانه و تمدید گواهی (cron)
```bash
chmod +x scripts/*.sh
crontab -e
```
این دو خط را اضافه کن (مسیر را با مسیر واقعی پروژه عوض کن):
```
30 2 * * *  /home/<کاربر>/manwear/scripts/backup.sh >> /home/<کاربر>/manwear/backups/backup.log 2>&1
15 3 * * 1  /home/<کاربر>/manwear/scripts/renew-cert.sh >> /home/<کاربر>/manwear/backups/renew.log 2>&1
```
- هر شب ساعت ۲:۳۰ یک پشتیبان در `backups/` ساخته می‌شود و فقط ۷ نسخهٔ آخر می‌ماند.
- هر دوشنبه گواهی بررسی می‌شود؛ فقط وقتی کمتر از ۳۰ روز مانده باشد تمدید می‌شود (چند ثانیه قطعی).

**یک‌بار دستی امتحان کن:** `./scripts/backup.sh` و ببین فایل `backups/manwear-….sql.gz` ساخته شد.
پشتیبان روی همان سرور در برابر خراب شدن دیسک کافی نیست؛ هر چند وقت یک‌بار پوشهٔ `backups/` را جای دیگری کپی کن (مثلاً `scp` یا rsync به یک سرور/هارد دیگر).

## ۶. بازیابی از پشتیبان
```bash
./scripts/restore.sh backups/manwear-<تاریخ>.sql.gz
```
قبل از جایگزینی، تأیید (`yes`) می‌خواهد. **حداقل یک‌بار** بازیابی را روی یک سرور آزمایشی امتحان کن؛ پشتیبانی که بازیابی‌اش را امتحان نکرده‌ای مطمئن نیست.

## ۷. به‌روزرسانی نسخه
```bash
./scripts/backup.sh                      # اول پشتیبان
git pull
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
docker compose exec api alembic upgrade head
```

## ۸. فهرست بررسی بعد از استقرار
- [ ] `http://app.example.ir` به `https://` هدایت می‌شود
- [ ] `https://app.example.ir/api/v1/health` جواب می‌دهد و `/docs` پیدا نمی‌شود (۴۰۴)
- [ ] ورود با رمز اشتباه ۵ بار پشت‌سرهم، پیام «تعداد تلاش‌های ناموفق زیاد است» می‌دهد
- [ ] از بیرون سرور، `http://IP-سرور:8000` و `IP-سرور:5432` بسته‌اند
- [ ] `backups/` بعد از اجرای دستی `backup.sh` فایل دارد
- [ ] کاربر admin رمز قوی دارد و رمز پیش‌فرض/نمونه‌ای در سیستم نمانده است (دادهٔ فرضی `demo_data` را روی سرور واقعی اجرا نکن)

## نکات امنیتی که باید بدانی
- محدودیت ورود (۵ تلاش ناموفق برای هر نام کاربری و ۲۰ برای هر IP در ۱۵ دقیقه) داخل حافظهٔ API است و فقط با **یک** worker درست کار می‌کند. تعداد workerهای uvicorn را بدون تغییر این بخش زیاد نکن. با ری‌استارت API شمارنده‌ها صفر می‌شوند.
- قفل شدن موقت نام کاربری یعنی کسی که نام کاربری را بداند می‌تواند ۱۵ دقیقه ورود آن کاربر را مسدود کند؛ برای تولیدی کوچک این معامله پذیرفته شده است.
- لاگ‌ها (`docker compose logs api`) رمز و توکن ندارند، ولی دسترسی به سرور را محدود نگه دار.

# SPEC — سامانه هوشمند تولیدی لباس مردانه

> هدف: یک وب‌اپ برای مدیریت سفارش، انبار، تولید، مالی و بازاریابی یک تولیدی کوچک لباس مردانه.
> اصل اول: **نرم‌افزار محاسبه و ثبت می‌کند، هوش مصنوعی فقط پیشنهاد می‌دهد، انسان تصمیم حساس را تأیید می‌کند.**

---

## ۱. اصول غیرقابل‌تغییر

1. محاسبات مالی، موجودی و بهای تمام‌شده فقط با کد قطعی انجام می‌شود، نه با مدل زبانی.
2. خروجی مدل زبانی هرگز SQL یا دستور اجرایی نیست؛ فقط JSON ساختاریافته (پیشنهاد).
3. AI در مرحله اول **فقط‌خواندنی** است (به دیتابیس چیزی نمی‌نویسد).
4. هر عملیات حساس: پیش‌نمایش ← تأیید کاربر مجاز ← بررسی دوباره قواعد در بک‌اند ← ثبت در یک تراکنش ← ثبت در لاگ ممیزی.
5. کنترل مجوز فقط سمت سرور؛ مخفی‌کردن دکمه کافی نیست.
6. هر رویداد فقط یک‌بار ثبت می‌شود و در همه گزارش‌ها از همان استفاده می‌شود.
7. هیچ رکورد مالی/موجودی حذف فیزیکی نمی‌شود؛ فقط ابطال یا اصلاح با سند معکوس.

---

## ۲. پشته فنی

| بخش | انتخاب |
|---|---|
| بک‌اند | Python 3.12 + FastAPI + SQLAlchemy 2 + Alembic |
| دیتابیس | PostgreSQL 16 |
| فرانت‌اند | React + Vite + TypeScript، راست‌به‌چپ (RTL)، فونت Vazirmatn، تقویم شمسی |
| احراز هویت | JWT (access کوتاه + refresh)، هش رمز با argon2 |
| صف/کارهای زمان‌بندی‌شده | APScheduler (خلاصه روزانه، هشدارها) |
| AI | کلاینت سازگار با OpenAI-API (مثلاً DeepSeek) از طریق متغیر محیطی؛ قابل تعویض |
| استقرار | Docker Compose (`db`, `api`, `web`, `nginx`) + HTTPS |
| تست | pytest (بک‌اند)، Playwright (چند سناریوی اصلی) |

قراردادها: مبالغ به‌صورت عدد صحیح `BIGINT` (ریال) ذخیره شود؛ زمان‌ها UTC در دیتابیس و شمسی در UI؛ همه جداول دارای `id`, `created_at`, `updated_at`, `created_by`.

---

## ۳. ساختار پروژه

```
manwear/
├─ docker-compose.yml
├─ .env.example
├─ backend/
│  ├─ app/
│  │  ├─ main.py
│  │  ├─ core/        # config, security, deps, permissions
│  │  ├─ models/      # SQLAlchemy
│  │  ├─ schemas/     # Pydantic
│  │  ├─ services/    # قواعد قطعی (orders, inventory, production, finance, purchasing, marketing)
│  │  ├─ api/         # routerها
│  │  ├─ ai/          # providers, prompts, tools, schemas پیشنهاد
│  │  └─ jobs/        # کارهای زمان‌بندی‌شده
│  ├─ alembic/
│  └─ tests/
└─ frontend/
   └─ src/ (pages, components, api, i18n, auth)
```

قانون لایه‌ها: `api` ← `services` ← `models`. منطق کسب‌وکار فقط در `services`. ماژول `ai` فقط از توابع **خواندنی** `services` استفاده می‌کند.

---

## ۴. نقش‌ها و مجوزها

| نقش | دسترسی |
|---|---|
| `admin` | همه چیز + مدیریت کاربران |
| `manager` | همه گزارش‌ها، تأیید قیمت/خرید/برنامه/مالی، دستیار AI |
| `sales` | مشتری، سرنخ، پیش‌فاکتور، ثبت سفارش، فروش‌گزارش |
| `warehouse` | رسید/حواله، موجودی، دریافت کالای خرید |
| `production` | ثبت نتیجه تولید، وضعیت مراحل |
| `quality` | کنترل کیفیت، تصمیم دوباره‌کاری (پیشنهاد؛ تأیید نهایی با manager) |
| `accountant` | ثبت و کنترل اسناد مالی، گزارش مالی |

مجوزها به‌صورت `resource:action` (مثل `order:approve`, `stock:issue`, `finance:close_period`) در جدول نگاشت نقش→مجوز نگه‌داری و با dependency در FastAPI روی هر endpoint اعمال شود.

### عملیات نیازمند تأیید انسان (HITL)

| کد | عملیات | تأییدکننده |
|---|---|---|
| `price.approve` | قیمت نهایی، تخفیف، شرایط، تعهد زمان تحویل | manager |
| `purchase.approve` | انتخاب تأمین‌کننده و تأیید سفارش خرید | manager |
| `schedule.change` | تغییر اولویت تولید / جابه‌جایی تحویل | manager |
| `quality.decide` | پذیرش/رد کیفیت، دوباره‌کاری، تکلیف کالای معیوب | manager |
| `finance.pay` / `finance.amend` / `finance.close_period` | پرداخت، اصلاح سند، بستن دوره | manager (+accountant ثبت‌کننده) |
| `marketing.send` | تأیید محتوای تبلیغاتی و ارسال پیام انبوه | manager |
| `sensitive.*` | حذف/ابطال سند، تغییر دستی موجودی، ثبت پرداخت | manager |

---

## ۵. مدل داده (جداول اصلی)

**پایه:** `users`, `roles`, `permissions`, `role_permissions`, `customers`, `suppliers`, `products`, `materials`

**محصول و مصرف:**
- `product_variants` (product_id, size, color, sku)
- `bom_items` (product_id, material_id, qty_per_unit, waste_percent)

**سفارش:**
- `orders` (customer_id, status, due_date, total_price, price_approved_by/at, note)
- `order_items` (order_id, variant_id, qty, unit_price)

**انبار (دفتر حرکات — موجودی = جمع حرکات):**
- `material_moves` (material_id, qty ±, type: `receipt|issue|adjust|return`, ref_type, ref_id, unit_cost)
- `product_moves` (variant_id, qty ±, type: `production_in|delivery|adjust`, ref_type, ref_id)
- `materials.min_stock` برای هشدار

**خرید:**
- `purchase_requests` (order_id?, status) + `purchase_request_items`
- `purchase_orders` (supplier_id, status, approved_by/at) + `purchase_order_items` (material_id, qty, unit_price, received_qty)

**تولید:**
- `production_steps` (تعریف مراحل: برش=1، دوخت=2، اتو=3، کنترل کیفیت=4، بسته‌بندی=5)
- `production_runs` (order_id, status)
- `production_logs` (run_id, step_id, good_qty, defective_qty, scrap_qty, operator_id, at)
- `quality_checks` (run_id, result: `pass|fail`, reason, decision: `rework|accept|reject`, decided_by)

**مالی:**
- `financial_entries` (type: `income|expense|payment|receipt`, amount, date, description, order_id?, supplier_id?, customer_id?, status: `draft|approved|void`, approved_by)
- `accounting_periods` (start, end, status: `open|closed`)
- `cost_params` (نرخ دستمزد هر مرحله، درصد سربار — قابل ویرایش توسط manager)

**بازاریابی:**
- `leads` (source, contact, status: `new|following|quoted|converted|lost`)
- `quotes` (lead_id/customer_id, items, total, status)
- `campaigns` (content, status: `draft|approved|sent`, approved_by)

**هوش مصنوعی و ممیزی:**
- `ai_suggestions` (kind, payload JSON, evidence JSON, status: `proposed|approved|rejected|modified|expired`, decided_by, decided_at, model, created_at)
- `audit_log` (user_id, at, action, entity, entity_id, before JSON, after JSON, result, ip) — فقط افزودنی (append-only)

---

## ۶. وضعیت‌ها (State Machine)

**سفارش:**
`draft → pending_approval → approved → materials_check → (waiting_purchase) → materials_allocated → in_production → qc → (rework → in_production) → ready → delivered → closed`
(+ `cancelled` از هر حالت قبل از `in_production` با تأیید manager)

**درخواست/سفارش خرید:** `requested → approved → partially_received → received → payable_recorded`

**سند مالی:** `draft → approved → void`

انتقال‌های غیرمجاز در `services` با خطا رد شوند؛ هر انتقال در `audit_log` ثبت شود.

---

## ۷. گردشکار اصلی (از سفارش تا تحویل)

1. **ثبت مشتری و سفارش** — محصول، رنگ و سایز، تعداد، قیمت، موعد تحویل؛ فیلدهای ضروری اعتبارسنجی شود.
2. **بررسی و تأیید سفارش** — کنترل قیمت، ظرفیت، تاریخ تحویل؛ تأیید = `price.approve`.
3. **محاسبه نیاز مواد** — `نیاز = تعداد × مصرف واحد × (1 + درصد ضایعات)` برای هر ماده از `bom_items`.
4. **آیا مواد کافی است؟** (موجودی − مقدار رزرو‌شده برای سفارش‌های دیگر)
   - **خیر:** ثبت درخواست خرید (تهیه فهرست کسری) ← تأیید خرید و انتخاب تأمین‌کننده (HITL) ← دریافت کالا و رسید انبار.
   - **بله:** تأیید موجودی کافی.
5. **تخصیص و حواله مواد** — ثبت `material_moves(type=issue)` برای سفارش؛ موجودی منفی ممنوع.
6. **اجرای مراحل تولید** — برش، دوخت، اتو، بسته‌بندی (به ترتیب تعریف‌شده).
7. **ثبت نتیجه تولید** — تعداد سالم، معیوب، ضایعات هر مرحله؛ مجموع سالم+معیوب+ضایعات ≤ ورودی مرحله.
8. **کنترل کیفیت تأیید شد؟**
   - **خیر:** اصلاح/دوباره‌کاری (ثبت علت) و بازگشت به مرحله تولید؛ تصمیم = `quality.decide`.
   - **بله:** تحویل و بستن سفارش — ثبت خروج محصول، دریافت وجه، گزارش نهایی.

> همه تغییرات سفارش، تولید و موجودی با نام کاربر و زمان ثبت می‌شود.

---

## ۸. گردشکارهای پشتیبان

### ۸.۱ خرید و تأمین
ثبت درخواست خرید → تأیید سفارش خرید (تأمین‌کننده و قیمت) → دریافت کالا (کنترل مقدار + رسید انبار) → ثبت بدهی تأمین‌کننده و ارسال به بخش مالی.

### ۸.۲ مالی
ثبت رویداد مالی (فروش، هزینه، دریافت، پرداخت) → کنترل و تأیید سند (مبلغ، تاریخ، شرح، طرف حساب) → محاسبه شاخص‌ها (مانده حساب، بهای تمام‌شده) → گزارش مالی (فروش، هزینه، سود، جریان نقدی).

### ۸.۳ بازاریابی
ثبت سرنخ (منبع آشنایی، تماس) → پیگیری و پیش‌فاکتور → تبدیل به سفارش (با تأیید مشتری) → تحلیل فروش (پرفروش‌ترین محصول، مشتری تکراری).

### ۸.۴ داشبورد مدیر
هر سه جریان + تولید و موجودی در یک صفحه: تولید، موجودی، فروش، هزینه، بدهی و هشدارها.

---

## ۹. قواعد محاسباتی (قطعی)

- **موجودی ماده** = Σ `material_moves.qty` (موجودی قابل‌استفاده = موجودی − رزرو).
- **هشدار حداقل موجودی:** `موجودی < min_stock`.
- **قیمت تمام‌شده هر ماده:** میانگین موزون رسیدها.
- **بهای تمام‌شده سفارش** = مواد مصرفی واقعی + (دستمزد مراحل از `cost_params`) + (سربار = درصد از دستمزد/مواد طبق `cost_params`).
- **بهای هر واحد** = بهای تمام‌شده ÷ تعداد سالم تحویل‌شده.
- **مانده حساب مشتری/تأمین‌کننده** = Σ بدهکار − Σ بستانکار.
- **نرخ ضایعات** = (معیوب + ضایعات) ÷ ورودی مرحله.
- گزارش‌ها باید **قابل بازتولید** باشند: با همان بازه زمانی، همیشه همان عدد.
- فرمول‌ها در `services/finance.py` و `services/costing.py` با تست واحد پوشش داده شوند.

---

## ۱۰. دستیار هوشمند (AI)

### ۱۰.۱ جریان درخواست
1. درخواست کاربر (پرسش درباره سفارش، موجودی، هزینه، فروش)
2. **بررسی هویت و مجوز** — تعیین دسترسی کاربر
3. **دریافت داده مجاز** — خواندن از دیتابیس فقط با توابع مجاز و محدود (نه SQL آزاد)
4. **تحلیل توسط مدل** — خلاصه، کشف هشدار و پیشنهاد
5. **آیا عملیات تغییردهنده است؟**
   - **خیر:** پاسخ/گزارش همراه با **منبع و زمان داده**.
   - **بله:** نمایش پیش‌نمایش (شرح تغییر، مبلغ، اثر بر موجودی) ← کاربر تأیید می‌کند؟ **بله:** اجرای قواعد سامانه + ثبت در دیتابیس و لاگ ← **خیر:** لغو بدون تغییر.

### ۱۰.۲ قراردادها
- مدل فقط از **ابزارها (tools)** زیر استفاده می‌کند (همه فقط‌خواندنی و با فیلتر نقش کاربر):
  `get_orders`, `get_stock`, `get_material_needs`, `get_production_status`, `get_sales_summary`, `get_financial_summary`, `get_customers_summary`
- خروجی پیشنهاد باید با schema زیر معتبر شود، وگرنه رد می‌شود:

```json
{
  "kind": "reorder|delay_risk|anomaly|priority|summary|marketing_text",
  "title": "string",
  "reasons": ["string"],
  "evidence": [{"entity": "order|material|...", "id": 0, "metric": "string", "value": 0}],
  "proposed_action": {"type": "string", "params": {}},
  "confidence": 0.0
}
```

- `proposed_action` هرگز مستقیم اجرا نمی‌شود؛ کاربر مجاز با «تأیید / رد / اصلاح» تصمیم می‌گیرد و بک‌اند قواعد را دوباره بررسی می‌کند.
- به مدل فقط داده‌های لازم و محدود فرستاده شود (بدون رمز، بدون داده نامرتبط).
- هر پاسخ حاوی عدد باید به رکورد واقعی ارجاع داشته باشد؛ در غیر این صورت نمایش داده نشود.

### ۱۰.۳ قابلیت‌ها (فعال‌سازی مرحله‌ای)

| قابلیت | شرح | پیش‌شرط |
|---|---|---|
| پرسش‌وپاسخ مدیر | پاسخ درباره اطلاعات سامانه با ارجاع به داده واقعی | مرحله ۳ |
| خلاصه مدیریتی روزانه | خلاصه عملکرد و تغییرات مهم (ساعت ۰۷:۰۰) | مرحله ۳ |
| ناهنجاری | الگوی غیرعادی در هزینه، مصرف مواد، ضایعات، فروش | داده کافی |
| تأخیر سفارش | احتمال تأخیر بر اساس تاریخچه تولید | داده تاریخی کافی |
| مصرف مواد | پیش‌بینی مصرف و پیشنهاد مقدار/زمان سفارش مجدد | داده کافی |
| اولویت تولید | پیشنهاد اولویت با توجه به موعد، ظرفیت، مواد | مرحله ۳ |
| فروش و مشتری | روند فروش، گروه‌بندی مشتریان | داده کافی |
| محتوا و پاسخ | متن تبلیغاتی و پاسخ اولیه به مشتری (پیش‌نویس، نه ارسال) | مرحله ۳ |

ناهنجاری/پیش‌بینی ابتدا با روش‌های آماری ساده (میانگین متحرک، Z-score، رگرسیون ساده) پیاده شود؛ مدل زبانی فقط برای توضیح نتیجه.

---

## ۱۱. لاگ ممیزی

برای هر عملیات تغییردهنده و هر پیشنهاد/تصمیم AI ثبت شود: کاربر، زمان، عملیات، داده قبل و بعد، نتیجه. جدول `audit_log` با دسترسی فقط درج (بدون UPDATE/DELETE برای کاربر اپلیکیشن).

---

## ۱۲. API (خلاصه)

پیشوند `/api/v1` — همه نیازمند JWT و بررسی مجوز.

| گروه | endpointها |
|---|---|
| auth | `POST /auth/login`, `POST /auth/refresh`, `GET /auth/me` |
| customers | CRUD `/customers` |
| products | CRUD `/products`, `/products/{id}/bom` |
| orders | `GET/POST /orders`, `GET /orders/{id}`, `POST /orders/{id}/approve`, `/cancel`, `/material-needs`, `/allocate`, `/deliver` |
| inventory | `GET /materials`, `GET /materials/{id}/moves`, `POST /stock/receipt`, `POST /stock/issue`, `POST /stock/adjust` (حساس), `GET /stock/alerts` |
| purchasing | `POST /purchase-requests`, `POST /purchase-orders/{id}/approve`, `POST /purchase-orders/{id}/receive` |
| production | `POST /runs`, `POST /runs/{id}/log`, `POST /runs/{id}/qc`, `POST /runs/{id}/decision` |
| finance | `POST /finance/entries`, `POST /finance/entries/{id}/approve`, `/void`, `GET /finance/reports/*`, `POST /finance/periods/{id}/close` |
| marketing | `/leads`, `/quotes`, `POST /quotes/{id}/convert`, `/campaigns`, `POST /campaigns/{id}/approve`, `/send` |
| reports | `GET /reports/{sales|production|inventory|finance}?from=&to=` + خروجی Excel/CSV |
| dashboard | `GET /dashboard` |
| ai | `POST /ai/ask`, `GET /ai/suggestions`, `POST /ai/suggestions/{id}/decide` (approve/reject/modify) |
| audit | `GET /audit?entity=&user=&from=&to=` (admin/manager) |

خطاها: JSON با `code` و `message` فارسی؛ اعتبارسنجی با Pydantic.

---

## ۱۳. صفحات رابط کاربری

1. ورود
2. داشبورد مدیر (کارت‌ها: سفارش‌های باز، در حال تولید، موجودی کم، فروش ماه، هزینه ماه، بدهی‌ها، هشدارها + خلاصه AI)
3. مشتریان / سرنخ‌ها / پیش‌فاکتور
4. سفارش‌ها (فهرست، فرم، صفحه جزئیات با نوار وضعیت و دکمه‌های مجاز)
5. محصولات و BOM
6. انبار (موجودی، رسید، حواله، حرکات، هشدار)
7. خرید (درخواست‌ها، سفارش خرید، دریافت)
8. تولید (فهرست کارها، فرم ثبت نتیجه هر مرحله، کنترل کیفیت)
9. مالی (اسناد، گزارش‌ها، دوره‌ها)
10. بازاریابی (محتوا، کمپین)
11. دستیار هوشمند (چت + کارت پیشنهادها با «دلایل و داده‌های پشتیبان» و دکمه تأیید/رد/اصلاح)
12. گزارش‌ها
13. مدیریت کاربران و نقش‌ها / لاگ ممیزی

الزامات UI: RTL کامل، تاریخ شمسی، اعداد فارسی در نمایش، ریسپانسیو (موبایل برای ثبت تولید و انبار)، نمایش پیش‌نمایش اثر قبل از هر تأیید.

---

## ۱۴. متغیرهای محیطی (`.env.example`)

```
DATABASE_URL=postgresql+psycopg://manwear:CHANGE_ME@db:5432/manwear
JWT_SECRET=CHANGE_ME
JWT_ACCESS_MINUTES=30
JWT_REFRESH_DAYS=7
AI_ENABLED=false
AI_BASE_URL=https://api.deepseek.com
AI_API_KEY=
AI_MODEL=deepseek-chat
AI_DAILY_SUMMARY_TIME=07:00
TZ=Asia/Tehran
```

---

## ۱۵. مراحل پیاده‌سازی (به ترتیب اجرا)

### مرحله ۰ — زیرساخت
- [ ] ساخت ریپو، Docker Compose، PostgreSQL، FastAPI و React
- [ ] Alembic و مهاجرت اولیه
- [ ] احراز هویت، نقش‌ها، مجوزها، `audit_log`
- [ ] قالب RTL فرانت + تقویم شمسی

### مرحله ۱ — قواعد قطعی: سفارش، تولید، انبار (**بدون AI**)
- [ ] مشتری، محصول، BOM
- [ ] سفارش + ماشین وضعیت + تأیید (HITL)
- [ ] محاسبه نیاز مواد
- [ ] انبار: دفتر حرکات، رسید، حواله، هشدار حداقل موجودی
- [ ] درخواست خرید، تأیید سفارش خرید، دریافت کالا
- [ ] مراحل تولید، ثبت نتیجه، کنترل کیفیت، دوباره‌کاری
- [ ] تحویل و بستن سفارش
- [ ] داشبورد پایه + گزارش‌های عددی فروش/تولید/انبار
- [ ] تست‌های واحد قواعد (موجودی منفی، ضایعات، انتقال وضعیت، مجوز)

### مرحله ۲ — مالی و بهای تمام‌شده (**بدون AI**)
- [ ] اسناد مالی و تأیید، بدهی تأمین‌کننده، مانده مشتری
- [ ] `cost_params` و محاسبه بهای تمام‌شده
- [ ] گزارش‌های مالی + بستن دوره حسابداری
- [ ] بازاریابی پایه: سرنخ، پیش‌فاکتور، تبدیل به سفارش، تحلیل فروش

### مرحله ۳ — هوش مصنوعی (پس از جمع شدن داده کافی)
- [ ] ماژول `ai` با ابزارهای فقط‌خواندنی و اعتبارسنجی schema
- [ ] جدول `ai_suggestions` و جریان تأیید/رد/اصلاح
- [ ] پرسش‌وپاسخ مدیر + خلاصه روزانه
- [ ] اولویت تولید، ناهنجاری، پیش‌بینی تأخیر و مصرف مواد
- [ ] محتوای تبلیغاتی و پاسخ به مشتری (پیش‌نویس)
- [ ] (اختیاری، بعد از آزمون) اجرای خودکار عملیات کم‌ریسک

---

## ۱۶. معیارهای پذیرش

- [ ] یک سفارش را می‌توان از ثبت تا تحویل کامل، با همه وضعیت‌ها، طی کرد.
- [ ] موجودی هیچ ماده‌ای منفی نمی‌شود؛ هر تغییر موجودی یک حرکت ثبت‌شده دارد.
- [ ] کاربر بدون مجوز (حتی با فراخوانی مستقیم API) نمی‌تواند عملیات حساس انجام دهد.
- [ ] هر عملیات تغییردهنده در `audit_log` با داده قبل/بعد دیده می‌شود.
- [ ] گزارش یک بازه ثابت همیشه همان اعداد را می‌دهد.
- [ ] بهای تمام‌شده با محاسبه دستی نمونه یکسان است (تست واحد).
- [ ] AI هیچ رکوردی را بدون تأیید کاربر تغییر نمی‌دهد و پاسخ‌هایش منبع/زمان داده دارند.
- [ ] با `AI_ENABLED=false` کل سامانه بدون خطا کار می‌کند.
- [ ] `docker compose up` پروژه را کامل بالا می‌آورد.

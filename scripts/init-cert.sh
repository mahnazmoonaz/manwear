#!/usr/bin/env bash
# دریافت اولین گواهی Let's Encrypt. پیش‌نیاز: DNS دامنه به این سرور اشاره کند و پورت ۸۰ آزاد باشد (nginx هنوز بالا نیامده).
# استفاده: scripts/init-cert.sh your-domain.ir you@example.com
set -euo pipefail
cd "$(dirname "$0")/.."
DOMAIN="${1:?دامنه را بدهید}"; EMAIL="${2:?ایمیل را بدهید}"
mkdir -p certbot/conf
docker run --rm -p 80:80 -v "$PWD/certbot/conf:/etc/letsencrypt" certbot/certbot \
  certonly --standalone --non-interactive --agree-tos --cert-name manwear -m "$EMAIL" -d "$DOMAIN"
echo "گواهی ساخته شد: certbot/conf/live/manwear/"

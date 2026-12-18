#!/usr/bin/env bash
# تمدید گواهی؛ فقط وقتی کمتر از ۳۰ روز مانده باشد اجرا می‌شود (چند ثانیه nginx خاموش است). هفته‌ای یک‌بار در cron.
set -euo pipefail
cd "$(dirname "$0")/.."
CERT="certbot/conf/live/manwear/fullchain.pem"
COMPOSE="${COMPOSE:-docker compose -f docker-compose.yml -f docker-compose.prod.yml}"
[ -f "$CERT" ] || { echo "گواهی پیدا نشد؛ اول init-cert.sh را اجرا کنید." >&2; exit 1; }
if openssl x509 -checkend $((30 * 86400)) -noout -in "$CERT" >/dev/null; then
  echo "گواهی هنوز بیش از ۳۰ روز اعتبار دارد."; exit 0
fi
$COMPOSE stop nginx
trap '$COMPOSE start nginx' EXIT
docker run --rm -p 80:80 -v "$PWD/certbot/conf:/etc/letsencrypt" certbot/certbot renew --cert-name manwear --standalone --non-interactive
echo "گواهی تمدید شد."

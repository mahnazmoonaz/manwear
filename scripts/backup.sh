#!/usr/bin/env bash
# پشتیبان روزانهٔ PostgreSQL. نگهداری: KEEP نسخهٔ آخر (پیش‌فرض ۷).
# اجرا از هر جا: /مسیر/پروژه/scripts/backup.sh
set -euo pipefail
cd "$(dirname "$0")/.."

KEEP="${KEEP:-7}"
DIR="${BACKUP_DIR:-./backups}"
COMPOSE="${COMPOSE:-docker compose}"
[ -f .env ] && set -a && . ./.env && set +a
USER_DB="${POSTGRES_USER:-manwear}"; NAME_DB="${POSTGRES_DB:-manwear}"

mkdir -p "$DIR"
STAMP="$(date -u +%Y%m%d-%H%M%S)"
OUT="$DIR/manwear-$STAMP.sql.gz"
TMP="$OUT.partial"

# pg_dump داخل کانتینر db؛ رمز لازم نیست (اتصال محلی)
$COMPOSE exec -T db pg_dump -U "$USER_DB" -d "$NAME_DB" --no-owner | gzip -9 > "$TMP"

# فایل خالی یا خراب نباید جای نسخهٔ سالم را بگیرد
if ! gzip -t "$TMP" || [ "$(gzip -dc "$TMP" | wc -c)" -lt 100 ]; then
  rm -f "$TMP"
  echo "خطا: پشتیبان ساخته‌شده خالی یا خراب است." >&2
  exit 1
fi
mv "$TMP" "$OUT"
chmod 600 "$OUT"

# حذف نسخه‌های قدیمی‌تر از KEEP تای آخر
ls -1t "$DIR"/manwear-*.sql.gz 2>/dev/null | tail -n +"$((KEEP + 1))" | xargs -r rm -f --
echo "پشتیبان ساخته شد: $OUT"

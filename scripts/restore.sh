#!/usr/bin/env bash
# بازیابی از یک فایل پشتیبان: scripts/restore.sh backups/manwear-XXXX.sql.gz
# هشدار: همهٔ داده‌های فعلی دیتابیس را جایگزین می‌کند.
set -euo pipefail
cd "$(dirname "$0")/.."
FILE="${1:?مسیر فایل پشتیبان را بدهید}"
[ -f "$FILE" ] || { echo "فایل پیدا نشد: $FILE" >&2; exit 1; }
COMPOSE="${COMPOSE:-docker compose}"
[ -f .env ] && set -a && . ./.env && set +a
USER_DB="${POSTGRES_USER:-manwear}"; NAME_DB="${POSTGRES_DB:-manwear}"

read -r -p "داده‌های فعلی دیتابیس «$NAME_DB» پاک و با «$FILE» جایگزین می‌شود. ادامه؟ (بنویسید yes) " ok
[ "$ok" = "yes" ] || { echo "لغو شد."; exit 1; }

$COMPOSE stop api
$COMPOSE exec -T db psql -U "$USER_DB" -d postgres -c "DROP DATABASE IF EXISTS \"$NAME_DB\" WITH (FORCE)" -c "CREATE DATABASE \"$NAME_DB\" OWNER \"$USER_DB\""
gzip -dc "$FILE" | $COMPOSE exec -T db psql -v ON_ERROR_STOP=1 -U "$USER_DB" -d "$NAME_DB" -q
$COMPOSE start api
echo "بازیابی انجام شد."

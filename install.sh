#!/usr/bin/env bash
# نصب روی Debian 13 — اجرا با root:  sudo ./install.sh [domain]
# HTTPS خودکار (نیاز به دامنه‌ای که به این سرور اشاره می‌کند و پورت ۸۰/۴۴۳ باز):
#   sudo ENABLE_HTTPS=1 CERT_EMAIL=you@example.com ./install.sh translate.example.com
# انتخاب موتور ترجمه موقع نصب (اگه گوگل IP سرور رو بلاک کرده؛ در /etc/translator.env ذخیره می‌شه):
#   sudo ENGINES=mymemory MYMEMORY_EMAIL=you@example.com ./install.sh
#   (ENGINES: لیست جداشده با ویرگول از google, mymemory, libretranslate به ترتیب اولویت)
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "با root اجرا کنید (sudo ./install.sh)"; exit 1; }
DOMAIN="${1:-_}"
if [ "${ENABLE_HTTPS:-0}" = "1" ]; then
  [ "$DOMAIN" != "_" ] || { echo "برای HTTPS باید دامنه بدهید"; exit 1; }
  [ -n "${CERT_EMAIL:-}" ] || { echo "برای HTTPS مقدار CERT_EMAIL لازم است"; exit 1; }
fi
if [ -n "${ENGINES:-}" ] && ! [[ "$ENGINES" =~ ^(google|mymemory|libretranslate)(,(google|mymemory|libretranslate))*$ ]]; then
  echo "ENGINES نامعتبر است؛ فقط google, mymemory, libretranslate (با ویرگول، بدون فاصله)"; exit 1
fi
if [ -n "${MYMEMORY_EMAIL:-}" ] && ! [[ "$MYMEMORY_EMAIL" =~ ^[^[:space:]@]+@[^[:space:]@]+$ ]]; then
  echo "MYMEMORY_EMAIL نامعتبر است"; exit 1
fi
cd "$(dirname "$0")"

apt-get update
apt-get install -y nginx python3 sqlite3

id translator &>/dev/null || useradd --system --home-dir /opt/translator --shell /usr/sbin/nologin translator
install -d -m 755 /opt/translator /opt/translator/static
install -d -m 750 -o translator -g translator /var/lib/translator
install -m 644 app.py /opt/translator/app.py
install -m 644 static/index.html /opt/translator/static/index.html

if [ ! -f /etc/translator.env ]; then
  {
    echo "ADMIN_TOKEN=$(python3 -c 'import secrets;print(secrets.token_hex(16))')"
    echo "# موتورهای ترجمه به ترتیب اولویت: google , mymemory , libretranslate"
    echo "ENGINES=google"
    echo "# LIBRE_URL=http://127.0.0.1:5000"
    echo "# MYMEMORY_EMAIL=you@example.com"
    echo "# HTTPS_PROXY=http://host:port   (و NO_PROXY=127.0.0.1,localhost)"
  } > /etc/translator.env
  chmod 600 /etc/translator.env
fi

# مقدار KEY را در /etc/translator.env جایگزین (یا اضافه) می‌کند؛ مجوز فایل (600) حفظ می‌شود
set_env() {
  local k="$1" v="$2" tmp
  tmp="$(mktemp)"
  grep -v "^${k}=" /etc/translator.env > "$tmp" || true
  echo "${k}=${v}" >> "$tmp"
  cat "$tmp" > /etc/translator.env
  rm -f "$tmp"
}
# فقط اگه موقع نصب داده شده باشن عوض می‌شن؛ وگرنه مقدار قبلی فایل دست‌نخورده می‌مونه
[ -z "${ENGINES:-}" ] || set_env ENGINES "$ENGINES"
[ -z "${MYMEMORY_EMAIL:-}" ] || set_env MYMEMORY_EMAIL "$MYMEMORY_EMAIL"

install -m 644 translator.service /etc/systemd/system/translator.service
sed "s/__DOMAIN__/${DOMAIN}/" nginx-translator.conf > /etc/nginx/sites-available/translator
ln -sf /etc/nginx/sites-available/translator /etc/nginx/sites-enabled/translator
# سایت پیش‌فرض فقط وقتی حذف می‌شود که بدون دامنه (catch-all) نصب می‌کنیم؛ با دامنه‌ی مشخص نیازی نیست
# و سایت‌های دیگری که روی همین سرور هستند دست‌نخورده می‌مانند.
if [ "$DOMAIN" = "_" ]; then
  rm -f /etc/nginx/sites-enabled/default
fi

systemctl daemon-reload
systemctl enable translator
systemctl restart translator   # با enable --now فقط اولین‌بار شروع می‌شد؛ بدون restart، کد و تنظیمات جدید اعمال نمی‌شدن
nginx -t
systemctl enable nginx
systemctl reload nginx || systemctl restart nginx

if [ "${ENABLE_HTTPS:-0}" = "1" ]; then
  apt-get install -y certbot python3-certbot-nginx
  certbot --nginx -d "$DOMAIN" --non-interactive --agree-tos -m "$CERT_EMAIL" --redirect
fi

echo
SCHEME=http; [ "${ENABLE_HTTPS:-0}" = "1" ] && SCHEME=https
echo "✔ نصب شد: ${SCHEME}://${DOMAIN/_/IP-سرور}/"
echo "توکن ادمین (برای ویرایش عبارات تخصصی و اصلاح ترجمه):"
grep ADMIN_TOKEN /etc/translator.env

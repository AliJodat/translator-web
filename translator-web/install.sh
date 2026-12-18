#!/usr/bin/env bash
# نصب روی Debian 13 — اجرا با root:  sudo ./install.sh [domain]
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "با root اجرا کنید (sudo ./install.sh)"; exit 1; }
DOMAIN="${1:-_}"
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

install -m 644 translator.service /etc/systemd/system/translator.service
sed "s/__DOMAIN__/${DOMAIN}/" nginx-translator.conf > /etc/nginx/sites-available/translator
ln -sf /etc/nginx/sites-available/translator /etc/nginx/sites-enabled/translator
rm -f /etc/nginx/sites-enabled/default

systemctl daemon-reload
systemctl enable --now translator
nginx -t
systemctl enable nginx
systemctl reload nginx || systemctl restart nginx

echo
echo "✔ نصب شد: http://${DOMAIN/_/IP-سرور}/"
echo "توکن ادمین (برای ویرایش عبارات تخصصی و اصلاح ترجمه):"
grep ADMIN_TOKEN /etc/translator.env

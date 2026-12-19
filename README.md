# مترجم هوشمند وب (Debian 13 + Nginx)

## نصب
```bash
unzip translator-web.zip && cd translator-web
sudo ./install.sh translate.example.com     # یا بدون دامنه: sudo ./install.sh
```
در پایان آدرس سایت و توکن ادمین چاپ می‌شه (توکن توی `/etc/translator.env` هم هست).

## HTTPS (پیشنهادی، اگه دامنه دارید)
```bash
sudo apt install -y certbot python3-certbot-nginx
sudo certbot --nginx -d translate.example.com
```

## محدود کردن دسترسی با رمز عبور (اختیاری)
```bash
sudo apt install -y apache2-utils
sudo htpasswd -c /etc/nginx/translator.htpasswd myuser
sudo nano /etc/nginx/sites-available/translator   # دو خط auth_basic رو از کامنت دربیارید
sudo nginx -t && sudo systemctl reload nginx
```

## مدیریت
- وضعیت/لاگ: `systemctl status translator` ، `journalctl -u translator -f`
- داده‌ها (حافظه‌ی یادگیری، SQLite): `/var/lib/translator/translator.db` — برای پشتیبان‌گیری همین فایل رو کپی کنید.
- بروزرسانی: فایل‌های جدید رو کپی کنید و `sudo ./install.sh` رو دوباره بزنید (داده‌ها حفظ می‌شن).
- عوض کردن توکن: `/etc/translator.env` رو ویرایش و `systemctl restart translator` بزنید.
- حذف: `systemctl disable --now translator; rm -rf /opt/translator /var/lib/translator /etc/translator.env /etc/systemd/system/translator.service /etc/nginx/sites-*/translator`

## اگه گوگل IP سرور رو بلاک کرد («Sorry…» / «ارتباط با سرویس ترجمه برقرار نشد»)
۱) وضعیت موتورها رو ببینید (روی خود سرور):
```bash
curl -s http://127.0.0.1:8765/api/selftest
```
۲) موتور سالم رو توی `/etc/translator.env` اول لیست بذارید و سرویس رو ری‌استارت کنید:
```bash
ENGINES=libretranslate,mymemory     # یا فقط: ENGINES=mymemory
systemctl restart translator
```
- **mymemory**: بدون نصب چیزی کار می‌کنه، ولی سهمیه‌ی رایگان روزانه کمه (با `MYMEMORY_EMAIL=ایمیل‌شما` بیشتر می‌شه) و کیفیتش از گوگل پایین‌تره.
- **libretranslate** (روی همین سرور با Docker، آفلاین و بدون سهمیه):
```bash
docker run -d --name libretranslate --restart unless-stopped \
  -p 127.0.0.1:5000:5000 -e LT_LOAD_ONLY=en,fa libretranslate/libretranslate
```
  (بار اول مدل‌ها دانلود می‌شن؛ چند دقیقه صبر کنید. `LIBRE_URL` پیش‌فرض همون `http://127.0.0.1:5000` است.)
- **پروکسی**: `HTTPS_PROXY=http://host:port` و `NO_PROXY=127.0.0.1,localhost` رو به همون فایل اضافه کنید.

نکته: ترجمه‌ای که از موتور «غیر اصلی» (fallback) بیاد، توی حافظه‌ی دائمی ذخیره نمی‌شه تا ترجمه‌ی ضعیف ماندگار نشه.

# MrGenius PANEL

پنل مدیریت VPN با VLESS Reality، Trojan، VMess و Shadowsocks

## پیش‌نیاز
- سرور Ubuntu یا Debian با دسترسی root
- پورت‌های باز: 443، 8444، 8080، 8388، 2096 (با دامنه: 80 و 8443)

## نصب
```bash
apt-get update && apt-get install -y git && git clone https://github.com/gighxty7k/mrgenius-panel.git && bash mrgenius-panel/install.sh
```
رمز ادمین وسط نصب نمایش داده می‌شود؛ آن را ذخیره کنید.

## ورود به پنل
نام کاربری: `admin`

- با دامنه: `https://DOMAIN:8443`
- بدون دامنه: روی کامپیوتر خودتان اجرا کنید
  ```bash
  ssh -L 8000:127.0.0.1:8000 root@SERVER_IP
  ```
  سپس `http://127.0.0.1:8000` را باز کنید.

## افزودن سرور دوم
روی سرور اصلی:
```bash
bash mrgenius-panel/add_node.sh NODE_IP
```
سپس سرور را از بخش «سرورها» در پنل اضافه کنید.

## ربات تلگرام
- `/list` لیست کاربران
- `/add name gb days` ساخت کاربر (صفر = نامحدود)
- `/link name` لینک اشتراک
- `/del name` حذف کاربر

## به‌روزرسانی
```bash
cd mrgenius-panel && git pull && bash install.sh
```

## مشاهده خطاها
```bash
journalctl -u mrgenius -f
```

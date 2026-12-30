# MrGenius PANEL
## نصب یا ارتقا
`sudo bash install.sh` (کاربرهای قبلی حفظ می‌شوند)


پورت‌های لازم: 443 (VLESS)، 8444 (Trojan)، 8080 (VMess)، 8388 (Shadowsocks)، 2096 (ساب)، و برای دامنه 80 و 8443.

## ورود
- با دامنه: `https://DOMAIN:8443`
- بدون دامنه: `ssh -L 8000:127.0.0.1:8000 root@SERVER_IP` سپس `http://127.0.0.1:8000`
  ساب روی HTTP رمزنگاری نمی‌شود؛ دامنه توصیه می‌شود.

## سرور اضافه
روی سرور اصلی `bash add_node.sh NODE_IP` و بعد افزودن در پنل.

## ربات
دستورها: `/list` ، `/add name gb days` (صفر = نامحدود) ، `/link name` ، `/del name`

## خطاها
`journalctl -u mrgenius -f`


## نصب سریع
```bash
apt-get update && apt-get install -y git && git clone https://github.com/gighxty7k/mrgenius-panel.git && bash mrgenius-panel/install.sh
```

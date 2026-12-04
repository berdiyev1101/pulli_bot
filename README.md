# 🎬 Telegram Kino Bot

aiogram 3 asosidagi kino bot: kinolar maxsus kod orqali beriladi, pullik kinolar
karta orqali to'lov va admin tasdig'idan keyin yuboriladi, majburiy obuna bor.

## Tuzilishi

```
main.py              — ishga tushirish nuqtasi
config.py            — .env ni o'qish va tekshirish
database.py          — SQLite: jadvallar va so'rov yordamchilari
filters.py, utils.py — admin filtri, sana formati
handlers/            — xabar va tugmalarni qayta ishlash
  admin.py             admin menyusi, kinolarni boshqarish
  admin_settings.py    to'lov kartasi
  admin_channels.py    majburiy obuna kanallari
  admin_stats.py       statistika
  payments.py          chek yuborish, tasdiqlash, rad etish
  subscription.py      «Obunani tekshirish» tugmasi
  user.py              foydalanuvchi menyusi, kod bo'yicha qidiruv
  errors.py            umumiy xatolarni ushlash
middlewares/         — har bir xabarda: foydalanuvchini saqlash, obunani tekshirish
keyboards/, states/  — tugmalar va jarayon holatlari
services/            — biznes qoidalar (kino, to'lov, kanal, statistika)
tests/               — avtomatik testlar (haqiqiy Telegram'ga hech narsa yubormaydi)
backup_db.py         — bazaning zaxira nusxasi
start_bot.bat        — Windows'da ishga tushirish
deploy/              — Linux serverda 24/7 ishlatish
```

## Kompyuterda ishga tushirish (Windows)

```
cd d:\python\pulli_bot
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python check_setup.py
.venv\Scripts\python main.py
```

Yoki `start_bot.bat` ni ikki marta bosing — bot to'xtab qolsa o'zi qayta yoqiladi.

**Muhim:** bitta token bilan bot faqat **bitta joyda** ishlashi kerak. Ikki nusxa
ishlasa, ular bir-biriga xalaqit beradi (logda `Conflict` xatosi chiqadi).

## Testlar

```
.venv\Scripts\python -m unittest discover -s tests -t . -v
```

## 24/7 ishlatish — Render (bepul) + UptimeRobot

Render'ning bepul tarifida disk vaqtinchalik: server qayta ishga tushganda baza
o'chib ketadi. Shuning uchun baza avtomatik ravishda yopiq Telegram kanalga
zaxiralanadi va ishga tushishda o'sha yerdan tiklanadi.

1. **Zaxira kanali.** Telegramda yopiq kanal yarating va botni unga admin qiling.
   Bot boshqa joyda ishlamayotganda kompyuterda ishga tushiring:
   `python setup_backup.py`. U `BACKUP_CHAT_ID` qiymatini chiqarib beradi.
   Kanaldagi qadalgan faylni o'chirmang!
2. **Render.** render.com → *New → Blueprint* → GitHub'dagi `pulli_bot` repo.
   `render.yaml` o'qiladi. So'ralganda `BOT_TOKEN`, `ADMIN_IDS` va
   `BACKUP_CHAT_ID` qiymatlarini kiriting.
3. **UptimeRobot.** uptimerobot.com → *Add New Monitor* → HTTP(s),
   URL: `https://<servis-nomi>.onrender.com/health`, interval: 5 daqiqa.
   Shunda server uxlab qolmaydi.

Bot bir vaqtda faqat bitta joyda ishlashi kerak: Render'da ishga tushgach,
kompyuterdagi botni yoqmang.

## 24/7 ishlatish — Linux server (VPS)

Kompyuter o'chsa yoki internet uzilsa, bot ham to'xtaydi. Doimiy ishlashi uchun
botni serverga qo'ying (Ubuntu 22.04 yoki 24.04, 1 GB RAM yetarli). Bepul variant:
Oracle Cloud «Always Free» — `VM.Standard.E2.1.Micro` server.

Quyidagi buyruqlarda:
- `SERVER_IP` — serveringizning ochiq (public) IP manzili;
- `ubuntu` — Oracle va Google serverlaridagi foydalanuvchi nomi (boshqa VPS'larda
  ko'pincha `root`);
- `-i C:\yo'l\kalit.key` — server yaratilganda yuklab olingan SSH kalit fayli
  (parol bilan kiriladigan VPS'da bu qism kerak emas).

### 1. Kompyuterda: botni to'xtatib, arxivga joylash

Avval kompyuterdagi botni to'xtating (oynani yoping yoki `Ctrl+C`), keyin
PowerShell'da:

```
cd d:\python
tar --exclude=.venv --exclude=__pycache__ --exclude=logs --exclude=backups -czf kino-bot.tar.gz -C d:\python pulli_bot
scp -i C:\yo'l\kalit.key kino-bot.tar.gz ubuntu@SERVER_IP:/tmp/
```

Arxivga `.env` va `kino_bot.db` ham kiradi — kinolar, to'lovlar, karta va
kanallar serverga ko'chadi.

### 2. Serverda: dastur va foydalanuvchi

```
ssh -i C:\yo'l\kalit.key ubuntu@SERVER_IP
sudo apt update && sudo apt install -y python3 python3-venv
sudo useradd --system --create-home --home-dir /opt/kino-bot --shell /usr/sbin/nologin kinobot
sudo tar -xzf /tmp/kino-bot.tar.gz -C /opt/kino-bot --strip-components=1
cd /opt/kino-bot
sudo python3 -m venv .venv
sudo .venv/bin/pip install -r requirements.txt
sudo chown -R kinobot:kinobot /opt/kino-bot
sudo chmod 600 /opt/kino-bot/.env
```

### 3. Tekshirish

```
sudo -u kinobot .venv/bin/python check_setup.py
sudo -u kinobot .venv/bin/python -m unittest discover -s tests -t .
```

### 4. Xizmat sifatida yoqish

```
sudo cp /opt/kino-bot/deploy/kino-bot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now kino-bot
sudo systemctl status kino-bot
```

Endi server qayta yoqilsa ham, bot xato bilan to'xtasa ham, u o'zi qayta ishga tushadi.

### Kundalik buyruqlar

| Vazifa | Buyruq |
|---|---|
| Holatini ko'rish | `sudo systemctl status kino-bot` |
| Jonli log | `sudo journalctl -u kino-bot -f` |
| Log fayli | `sudo tail -f /opt/kino-bot/logs/bot.log` |
| Qayta ishga tushirish | `sudo systemctl restart kino-bot` |
| To'xtatish | `sudo systemctl stop kino-bot` |

### Kodni yangilash

Kompyuterda o'zgartirilgan faylni serverga ko'chirib, botni qayta yoqing:

```
scp -i C:\yo'l\kalit.key handlers\user.py ubuntu@SERVER_IP:/tmp/
ssh -i C:\yo'l\kalit.key ubuntu@SERVER_IP "sudo cp /tmp/user.py /opt/kino-bot/handlers/ && sudo chown -R kinobot:kinobot /opt/kino-bot && sudo systemctl restart kino-bot"
```

### Har kuni avtomatik zaxira nusxa

```
sudo crontab -u kinobot -e
```

Ochilgan faylning oxiriga qo'shing (har kuni soat 04:00 da, oxirgi 14 nusxa saqlanadi):

```
0 4 * * * cd /opt/kino-bot && .venv/bin/python backup_db.py >> logs/backup.log 2>&1
```

## Yangi majburiy kanal qo'shish

1. Botni kanalga **administrator** qilib qo'shing.
2. Admin panel → «📢 Kanallar» → «➕ Kanal qo‘shish».
3. `@kanal_nomi` yoki `https://t.me/kanal_nomi` yuboring. Yopiq kanal bo'lsa —
   undagi istalgan postni botga uzating (forward).

## Xavfsizlik eslatmalari

- `.env` faylini hech kimga bermang va internetga joylamang. Token oshkor bo'lsa:
  @BotFather → `/revoke` → yangi tokenni `.env` ga yozing va botni qayta yoqing.
- Admin huquqi faqat `.env` dagi `ADMIN_IDS` orqali beriladi.
- `kino_bot.db` — barcha ma'lumotlar shu faylda. Zaxira nusxasini muntazam oling.

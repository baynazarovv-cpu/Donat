# DonatShop24 — Telegram savdo boti

Mavjud Mini App dizayni saqlangan. Python 3.10+ va SQLite bilan ishlaydigan backend; qo'shimcha Python kutubxonasi talab qilinmaydi.

## Ishga tushirish (server yoki Termux)

1. Eski Termux bot ishlayotgan bo'lsa, yangi polling botni ishga tushirishdan oldin uni to'xtating. Eski ma'lumotlar bazasidan zaxira oling; bu loyiha eski ma'lumotlarni avtomatik import qilmaydi.
2. GitHub Pages orqali aynan shu branchdagi index.html ni HTTPS da joylashtiring yoki boshqa statik HTTPS hostingdan foydalaning. Bot chatidagi **Do'kon** klaviatura tugmasidan oching; Telegram WebApp.sendData boshqa launch usullarida ishlamasligi mumkin.
3. `.env.example` ni `.env` nomi bilan serverga ko'chiring. BotFather tokenini faqat o'sha maxfiy faylga kiriting. ADMIN_ID — egasining raqamli Telegram ID si; MINI_APP_URL — HTTPS manzil. Faylni GitHub'ga yubormang.
4. Linux/Termux terminal:
   ```bash
   chmod 600 .env
   set -a
   . ./.env
   set +a
   python3 bot.py
   ```
   Termuxda doimiy ishlashi kafolatlanmaydi. Linux VPS da systemd yoki boshqa process supervisor bilan ishga tushiring. `DB_PATH` orqali doimiy diskdagi bazani tanlash mumkin.
5. Admin chatidan /start, /admin, /catalog yuboring. Har bir sotiladigan mahsulot uchun **Stars (XTR)** narxini /price MAHSULOT_ID NARX orqali belgilang. Boshlanishida narxlar ataylab 0 (sotuv o'chirilgan). Eski so'm narxlarini avtomatik Starsga aylantirmadik.
6. Mijoz /start orqali do'konni ochadi, savatni yuboradi, botda joriy narxni tekshiradi va /confirm ID orqali Telegram Stars hisob-fakturasini oladi. Bot Telegram'dan successful_payment kelgandan keyingina to'lovni qayd etadi. Mahsulot yetkazilishi avtomatik emas; admin yetkazgach /done ID. Sotib olishdan oldin sotuvchi mahsulot mavjudligi va qaytarish shartlarini tekshirishi kerak.

## Administrator

- /all — oxirgi 25 buyurtma
- /report day yoki /report month — buyurtma va yalpi tasdiqlangan to'lovlar; bot ishlayotganida kunlik hisobot Toshkent vaqti bilan 20:00 dan keyin avtomatik yuboriladi.
- /price ID NARX — serverdagi Stars narxi
- /done ID — to'langan buyurtma yetkazilganini qayd etish
- /refund ID — hali yetkazilmagan to'langan buyurtma uchun Stars qaytarish
- /reply USER_ID xabar — yordam so'roviga javob
- /paysupport — to'lov bo'yicha yordam; /help matn orqali adminga yuborish

Agar checkout bosqichi sim yoki ilova uzilishi sabab tugallanmasa, buyurtma bloklangan holda qolishi mumkin. Admin Telegram to'lovlarini tekshirmasdan yangi hisob-faktura yaratmasin. Mazkur v1 uchun avtomatik yarashuv mexanizmi yo'q.

## AI yordamchi

OPENAI_API_KEY va OPENAI_MODEL maxfiy muhitda sozlansa, oddiy mijoz savollariga katalog asosida javob beradi. AI to'lov, refund, buyurtma holati yoki narxni o'zgartira olmaydi; bular ishonchli Telegram yangilanishi yoki faqat ADMIN_ID tomonidan bajariladi. AI xizmatiga so'ralgan matn va katalog yuboriladi, shaxsiy ID/buyurtma tarixi yuborilmaydi; mijozga maxfiy ma'lumot kiritmaslikni ayting. API xarajati alohida bo'lishi mumkin. OpenClaw hozircha ulanmagan.

## Sinov

`python3 -m unittest -v` — mahalliy baza, narx, egasi, to'lov va status tekshiruvlari. Production token, jonli to'lovlar va hosting alohida sinovdan o'tishi kerak. Baza va server loglarini zaxiralang. Bu dastlabki versiya; yetkazib beruvchi integratsiyasi yo'q.

Telegram Stars qoidalari: https://core.telegram.org/bots/payments-stars

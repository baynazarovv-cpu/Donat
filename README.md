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
6. Mijoz /start orqali do'konni ochadi, savatni yuboradi, botda joriy narxni tekshiradi va /confirm ID orqali Telegram Stars hisob-fakturasini oladi. Bot Telegram'dan successful_payment kelgandan keyingina to'lovni qayd etadi. Sukut bo’yicha mahsulot yetkazilishi qo’lda; admin yetkazgach /done ID. YuPay avtomatik rejimini quyidagi bo’limdan sozlash mumkin. Sotib olishdan oldin sotuvchi mahsulot mavjudligi va qaytarish shartlarini tekshirishi kerak.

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

`python3 -m unittest -v` — mahalliy baza, narx, egasi, to'lov va status tekshiruvlari. Production token, jonli to'lovlar va hosting alohida sinovdan o'tishi kerak. Baza va server loglarini zaxiralang. Bu dastlabki versiya; Yetkazib beruvchi integratsiyasi faqat ixtiyoriy va sozlanganidan keyin ishlaydi.

Telegram Stars qoidalari: https://core.telegram.org/bots/payments-stars

## Ixtiyoriy avtomatik yetkazish: YuPay Merchant

- YuPay — tashqi ulgurji ta'minotchi. Havola: https://reseller.yupay.uz/en/docs . Savdo hisobingiz, API kalitingiz va oldindan to'ldirilgan depozit kerak; API real xarid qiladi va sandbox yo'q. Hisob, tariflar va mahsulot mavjudligi egasi tomonidan tekshiriladi.
- `AUTO_DELIVERY=0` sukut bo'yicha. `YUPAY_API_KEY` ni faqat VPS maxfiy muhitiga kiriting. `GET /merchant/v1/me` va `GET /merchant/v1/catalog` orqali hisob va SKUlarni tekshiring; ular xarid emas.
- `yupay-products.example.json` faqat shakl namunasi (soxta SKU, nol narx). Uni `yupay-products.json` ga ko'chiring. Har bir mahalliy o'yin/mahsulot uchun haqiqiy SKU, kind, joriy expected_price, talab qilinadigan fields va player check brand/player_field/server_field qiymatlarini katalogdan qo'lda moslang. "unit" uchun quantity, "amount" uchun amount_usd ham kerak. Faqat validator ishlamaydigan va tekshirilgan voucher/subscription mahsulotiga allow_without_validation=true qo'ying. Xaridor ID qiymatlari Mini App tartibida yuboriladi.
- `YUPAY_MAX_ORDER_USD` — owner belgilaydigan har bir xarid uchun maksimal dollar miqdori (ta'minotchi 2% narx toleransi ham hisobga olinadi). Yetkazib berish rejimida bitta buyurtmada bitta mahsulot sotiladi. Sotuvchi Stars narxlarini, valyuta konvertatsiyasi, komissiya va depozitni foydali hamda mos qilib alohida belgilashi shart; bu dastur ularni avtomatik hisoblamaydi.
- `AUTO_DELIVERY=1` faqat egasi hisob, katalog, narx, shartlar va limitni tasdiqlagach yoqiladi. O'yin ID validatorida valid natija talab qilinadi. To'lov tasdiqlanishidan oldin real buyurtma yuborilmaydi. Telegram successful_payment dan keyin SQLite job ishlaydi. Bir xil merchant_order_id har bir retryda saqlanadi; avval status so'raladi, faqat 404 bo'lsa buyurtma yaratiladi. Yetkazish tasdiqlansa mijozga xabar (voucher bo'lsa maxfiy kod) yuboriladi.
- Yetkazish noaniq yoki muvaffaqiyatsiz bo'lsa avtomatik refund qilinmaydi; administrator YuPay va Telegram hisoblarini tekshirishi kerak. Manual /done va /refund avtomatik buyurtmalarda bloklangan. Hozircha to'liq refund yarashuvi qo'lda; xizmatni ishlatishdan avval jonli sinov zarur. Bir xil bazaga faqat bitta bot nusxasini ulang.
- Mijozlarga o'yin ID va boshqa target identifikatori buyurtma uchun ta'minotchiga uzatilishini bildiring. Voucher kodi yoki API kalitini logga yozmang. Mijozlarga Telegram Stars siyosatiga muvofiq shartlarni taqdim eting.

## Railway
Dockerfile builds the Python app. `server.py` serves the Mini App, health endpoint and read-only public product prices at /api/catalog, and starts the polling worker once BOT_TOKEN and ADMIN_ID are present. Mount a persistent volume at /data and set DB_PATH=/data/donat.sqlite3, MINI_APP_URL to the generated HTTPS domain. Optionally provide private catalog mappings in YUPAY_PRODUCTS_JSON instead of a local file. Free plan limits may pause service; credentials are set in Railway Variables, never in the public repository.

The Mini App uses current SQLite Stars prices; price 0 or an unavailable catalog prevents adding products to the cart. No price was set by this update.

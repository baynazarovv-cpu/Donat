# DonatShop24 — mustaqil UZS veb-do‘kon
Telegram bot yordam va eski buyurtmalar uchun qoladi. Bot yoki Mini App ichida yangi savdo va Stars hisob-fakturasi o‘chirilgan; oldindan ruxsat etilgan eski to‘lov hodisalari qayd qilinadi. Mustaqil sayt oddiy brauzerda ishlaydi. YuPay avtomatik xaridi ishlamaydi; eski read-only admin katalog buyruqlari saqlangan.

## Ishga tushirish
Python 3.12, standart kutubxona, Dockerfile. Railway mavjud volume va DB_PATH=/data/donat.sqlite3 ni o‘zgartirmang. BOT_TOKEN, ADMIN_ID maxfiy muhitda qoladi. Eski orders/products/delivery_jobs va Stars narxlari saqlanadi. UZS buyurtmalari va narxlari alohida web_orders/web_prices jadvallarida. Har bir narx dastlab 0.

Live checkout default yopiq. Egasi alohida tasdiqlagach:
1. Sotish huquqi, mahsulotlar mavjudligi, so‘mdagi narxlar, to‘lov/refund shartlari va rasmiy merchant hisobini tekshiring.
2. /webprice ID SUMMA orqali tasdiqlangan narxlarni kiriting; 0 mahsulotni yopadi.
3. WEB_PAYMENT_INSTRUCTIONS orqali rasmiy, tasdiqlangan merchant to‘lov yo‘riqnomasi va WEB_SUPPORT_EMAIL orqali jamoatchilik uchun yordam emailini sozlang. Parol, PIN, OTP yoki karta maxfiy ma'lumotlarini kiritmang.
4. Faqat owner roziligidan keyin WEB_STORE_ENABLED=1. Sayt to‘lovni boshlamaydi, kartadan pul olmaydi va provider API bilan integratsiya qilinmagan. To‘lov merchant tizimida alohida amalga oshiriladi va tekshiriladi. CLICK yoki Payme bilan avtomatik to‘lov alohida merchant integratsiyasi va sinovini talab qiladi.
5. Buyurtma identifikatori va aniq summa orqali merchant bank yozuvini mustaqil tekshiring; skrinshot to‘lov isboti emas. Buyurtma tokeni maxfiy.

## Admin
- /webprices — UZS katalog va ID
- /webprice ID SUMMA — tasdiqlangan so‘mdagi narx (0: yopiq)
- /weborders — oxirgi sayt buyurtmalari
- /webpaid ID SUMMA TRANZAKSIYA_ID — faqat real merchant yozuvini tekshirgandan keyin; bir tranzaksiya qayta ishlatilmaydi
- /webdone ID [kod yoki izoh] — qo‘lda yetkazilgandan keyin; izoh faqat maxfiy tracking kodi bilan saytda ko‘rinadi
- /webcancel ID — to‘lanmagan buyurtmani bekor qilish
- /all /report /done /refund — eski Telegram buyurtmalari uchun
- /supplier /supplier_catalog /match — faqat YuPay o‘qish; xarid yo‘q
- /help /paysupport — yordam

Saytda xaridor buyurtma holatini maxfiy kod bilan tekshiradi. To‘lovni qaytarish, nizo, soliq/fiskalizatsiya va yuridik talablar merchant egasi tomonidan mustaqil hal qilinadi. Sayt checkout’ini ochishdan oldin shularni tasdiqlang. Real to‘lov sinovi yo‘q.

## Sinov
python3 -m unittest discover -v — faqat vaqtinchalik SQLite va mock API. /health; /api/catalog UZS, /api/order va /api/status POST.

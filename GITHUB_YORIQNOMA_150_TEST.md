# 150 ta testni @toshkent_vohasi botiga ulash

## Reja
- 150 ta test: 30 kun × 5 ta.
- Toshkent vaqti: 09:00, 11:00, 14:00, 16:00, 18:00.
- Boshlanish: 2026-12-03.
- Bot tokeni bu fayllarda yo‘q; GitHub Secrets ichidagi BOT_TOKEN ishlatiladi.

## Repository'ga qo‘shiladigan / almashtiriladigan fayllar

1. `quiz_savollar_150_test.py` — yangi fayl, repository ildiziga qo‘shiladi.
2. `send_quiz_once.py` — mavjud faylni almashtiradi.
3. `.github/workflows/quiz.yml` — mavjud workflow faylini almashtiradi.
4. `bot.py` — botning /future ro‘yxatini 30 kun × 5 ta va yangi sanalarga moslashtiradi; mavjud bot.py o‘rniga qo‘yiladi.

## GitHub Secrets
Repository → Settings → Secrets and variables → Actions → Repository secrets:
- `BOT_TOKEN` — BotFather'dan olingan yangi token.
`GITHUB_TOKEN` workflow'da avtomatik beriladi; alohida qo‘shish kerak emas.

## Ishga tushirish
Workflow fayli `main` branchga commit qilingach, GitHub → Actions → Toshkent Vohasi Quiz orqali ish holatini ko‘ring.
Jadval UTC cron orqali sozlangan: Tashkent UTC+5.

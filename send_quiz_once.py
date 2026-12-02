import os
import json
import base64
import urllib.request
import urllib.error
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

from telegram import Bot
from quiz_savollar_150_test import QUESTIONS

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")

CHANNEL_ID = os.getenv("CHANNEL_ID", "@toshkent_vohasi").strip()
TASHKENT = ZoneInfo("Asia/Tashkent")

# 150 savol = 30 kun × kuniga 5 ta.
# Boshlanish: 2026-yil 3-dekabr.
START_DATE = date(2026, 12, 3)
TOTAL_DAYS = 30

# GitHub Actions cron vaqtlari UTC; Toshkent vaqti UTC+5.
# Tashkent: 09:00, 11:00, 14:00, 16:00, 18:00.
CRON_SLOTS = {
    "0 4 * * *": 0,   # 09:00 Asia/Tashkent
    "0 6 * * *": 1,   # 11:00
    "0 9 * * *": 2,   # 14:00
    "0 11 * * *": 3,  # 16:00
    "0 13 * * *": 4,  # 18:00
}
MANUAL_SLOTS = {9: 0, 11: 1, 14: 2, 16: 3, 18: 4}
SLOT_HOURS = (9, 11, 14, 16, 18)

REPO = os.getenv(
    "GITHUB_REPOSITORY",
    "uxolmurodov935-arch/toshkent-vohasi-quiz-bot",
).strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()


def github_request(url, method="GET", payload=None):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "toshkent-vohasi-quiz-bot",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=25) as response:
        body = response.read().decode("utf-8")
        return json.loads(body) if body else {}


def get_archive():
    """Return (archive_list, sha) so GitHub's archive.json can be updated safely."""
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q: arxivni o‘qish/yangilash mumkin emas.")
        return [], None

    url = f"https://api.github.com/repos/{REPO}/contents/archive.json"
    try:
        existing = github_request(url)
        sha = existing.get("sha")
        content = base64.b64decode(existing.get("content", "")).decode("utf-8")
        data = json.loads(content) if content.strip() else []
        return (data if isinstance(data, list) else []), sha
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return [], None
        raise


def save_archive(archive, sha):
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q: viktorina yuboriladi, ammo arxiv yangilanmaydi.")
        return

    url = f"https://api.github.com/repos/{REPO}/contents/archive.json"
    content = json.dumps(archive, ensure_ascii=False, indent=2).encode("utf-8")
    payload = {
        "message": "Update Toshkent Vohasi quiz archive",
        "content": base64.b64encode(content).decode("ascii"),
    }
    if sha:
        payload["sha"] = sha
    github_request(url, "PUT", payload)
    logging.info("archive.json yangilandi.")


async def main():
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN topilmadi. GitHub Secrets ichida BOT_TOKEN bo‘lishi kerak.")

    now = datetime.now(TASHKENT)
    day_number = (now.date() - START_DATE).days + 1
    if not 1 <= day_number <= TOTAL_DAYS:
        logging.info(
            "Viktorina davri tugagan yoki boshlanmagan. Davr: %s dan 30 kun.",
            START_DATE.isoformat(),
        )
        return

    schedule = os.getenv("SCHEDULE_CRON", "").strip()
    slot = CRON_SLOTS.get(schedule)
    if slot is None:
        slot = MANUAL_SLOTS.get(now.hour)
        if slot is None:
            logging.info("Qo‘lda ishga tushirish uchun Toshkent vaqti: 09:00, 11:00, 14:00, 16:00 yoki 18:00.")
            return

    target_time = f"{SLOT_HOURS[slot]:02d}:00"
    question_index = (day_number - 1) * 5 + slot
    if not 0 <= question_index < len(QUESTIONS):
        raise IndexError(f"Savol indeksi noto‘g‘ri: {question_index}")

    q = QUESTIONS[question_index]
    options = q["options"]
    correct = int(q["correct_option_id"])

    if len(options) != 4 or not 0 <= correct < len(options):
        raise ValueError(f"{q.get('id')}-savol: 4 ta variant va to‘g‘ri javob indeksini tekshiring.")
    if len(q["question"]) > 300:
        raise ValueError(f"{q.get('id')}-savol Telegram 300 belgilik savol limitidan uzun.")
    if any(len(option) > 100 for option in options):
        raise ValueError(f"{q.get('id')}-savol variantlaridan biri 100 belgidan uzun.")

    archive, archive_sha = get_archive()
    date_key = now.date().isoformat()

    # Bir xil sana/vaqt uchun qayta ishga tushsa, takroriy post yubormaydi.
    if any(item.get("date") == date_key and item.get("time") == target_time for item in archive):
        logging.info("%s %s uchun viktorina avval yuborilgan. Takrorlanmaydi.", date_key, target_time)
        return

    poll_question = f"{q['topic']}\n\n{q['question']}"
    explanation = q.get("explanation", f"To‘g‘ri javob: {options[correct]}")
    explanation = explanation[:200]

    async with Bot(token) as bot:
        message = await bot.send_poll(
            chat_id=CHANNEL_ID,
            question=poll_question,
            options=options,
            type="quiz",
            correct_option_id=correct,
            is_anonymous=True,
            explanation=explanation,
        )

    channel_username = CHANNEL_ID.lstrip("@")
    post_url = f"https://t.me/{channel_username}/{message.message_id}"
    entry = {
        "date": date_key,
        "time": target_time,
        "topic": q["topic"],
        "question": q["question"],
        "url": post_url,
        "message_id": message.message_id,
        "day": day_number,
        "slot": slot + 1,
        "question_id": q["id"],
    }
    archive.append(entry)
    save_archive(archive, archive_sha)
    logging.info(
        "Viktorina yuborildi: %s %s | kun %s | savol %s",
        date_key, target_time, day_number, q["id"],
    )


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())

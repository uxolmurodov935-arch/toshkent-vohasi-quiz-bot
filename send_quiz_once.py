import os
import json
import base64
import logging
import urllib.request
import urllib.error
from datetime import date, datetime
from zoneinfo import ZoneInfo

from telegram import Bot
from quiz_savollar_150_test import QUESTIONS


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)

CHANNEL_ID = os.getenv("CHANNEL_ID", "@toshkent_vohasi").strip()
TASHKENT = ZoneInfo("Asia/Tashkent")

# 150 ta savol = 30 kun x 5 ta savol.
START_DATE = date(2026, 12, 3)
TOTAL_DAYS = 30

# GitHub Actions cron UTC vaqtida ishlaydi. Toshkent UTC+5.
CRON_SLOTS = {
    "0 4 * * *": 0,   # 09:00
    "0 6 * * *": 1,   # 11:00
    "0 9 * * *": 2,   # 14:00
    "0 11 * * *": 3,  # 16:00
    "0 13 * * *": 4,  # 18:00
}
SLOT_HOURS = (9, 11, 14, 16, 18)

REPO = os.getenv(
    "GITHUB_REPOSITORY",
    "uxolmurodov935-arch/toshkent-vohasi-quiz-bot",
).strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()


def github_request(url, method="GET", payload=None):
    """GitHub Contents API bilan xavfsiz so‘rov."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "toshkent-vohasi-quiz-bot",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers=headers,
        method=method,
    )
    with urllib.request.urlopen(request, timeout=25) as response:
        response_text = response.read().decode("utf-8")
        return json.loads(response_text) if response_text else {}


def get_archive():
    """archive.json ichidagi postlar va fayl SHA qiymatini oladi."""
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q. Arxiv yangilanmaydi.")
        return [], None

    url = f"https://api.github.com/repos/{REPO}/contents/archive.json"
    try:
        result = github_request(url)
        sha = result.get("sha")
        encoded = result.get("content", "")
        decoded = base64.b64decode(encoded).decode("utf-8")
        data = json.loads(decoded) if decoded.strip() else []
        if isinstance(data, list):
            return data, sha
        logging.warning("archive.json ro‘yxat emas. Arxivni yangilash hozircha o‘tkazib yuboriladi.")
        return [], None
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            logging.info("archive.json topilmadi; yangi arxiv yaratiladi.")
            return [], None
        logging.warning("Arxivni o‘qishda GitHub API xatosi: %s", exc)
        return [], None
    except Exception as exc:
        logging.warning("Arxiv o‘qilmadi: %s", exc)
        return [], None


def save_archive(archive, sha):
    """Post havolasini archive.json fayliga yozadi. Xato bo‘lsa post bekor qilinmaydi."""
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q: Telegram posti yuborildi, ammo arxiv saqlanmadi.")
        return

    url = f"https://api.github.com/repos/{REPO}/contents/archive.json"
    raw = json.dumps(archive, ensure_ascii=False, indent=2).encode("utf-8")
    payload = {
        "message": "Update Toshkent Vohasi quiz archive",
        "content": base64.b64encode(raw).decode("ascii"),
    }
    if sha:
        payload["sha"] = sha

    try:
        github_request(url, method="PUT", payload=payload)
        logging.info("archive.json yangilandi.")
    except Exception as exc:
        logging.error("Telegram posti yuborildi, lekin archive.json saqlanmadi: %s", exc)


def choose_question(now):
    """Sinov rejimida 1-savolni, jadvalda esa vaqtga mos savolni tanlaydi."""
    test_mode = os.getenv("TEST_MODE", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    schedule = os.getenv("SCHEDULE_CRON", "").strip()

    if test_mode and not schedule:
        logging.info("SINOV REJIMI: 1-savol yuborish tanlandi.")
       return 0, None, f"TEST-{now.strftime('%Y%m%d-%H%M%S')}", True

    day_number = (now.date() - START_DATE).days + 1
    if not 1 <= day_number <= TOTAL_DAYS:
        logging.info(
            "Jadval davri faol emas. Boshlanish sanasi: %s; bugun: %s.",
            START_DATE.isoformat(),
            now.date().isoformat(),
        )
        return None

    slot = CRON_SLOTS.get(schedule)
    if slot is None:
        logging.error("SCHEDULE_CRON tanilmadi: %r", schedule)
        return None

    question_index = (day_number - 1) * 5 + slot
    return question_index, day_number, f"{SLOT_HOURS[slot]:02d}:00", False


async def main():
    logging.info("Viktorina skripti ishga tushdi.")

    token = os.getenv("BOT_TOKEN", "").strip()
    if not token:
        raise RuntimeError("BOT_TOKEN topilmadi. GitHub Secrets ichida BOT_TOKEN bo‘lishi kerak.")
    if not CHANNEL_ID:
        raise RuntimeError("CHANNEL_ID bo‘sh. Masalan: @toshkent_vohasi")
    if len(QUESTIONS) != 150:
        logging.warning("Savollar bankida 150 ta emas, %s ta savol bor.", len(QUESTIONS))

    now = datetime.now(TASHKENT)
    selection = choose_question(now)
    if selection is None:
        logging.warning("Hozir yuboriladigan savol tanlanmadi. Telegramga post yuborilmadi.")
        return

    question_index, day_number, target_time, is_test = selection
    if not 0 <= question_index < len(QUESTIONS):
        raise IndexError(f"Savol indeksi noto‘g‘ri: {question_index}")

    question = QUESTIONS[question_index]
    options = question.get("options", [])
    correct_option_id = int(question.get("correct_option_id", -1))

    if len(options) != 4:
        raise ValueError(f"{question.get('id')}-savolda 4 ta variant bo‘lishi kerak.")
    if not 0 <= correct_option_id < len(options):
        raise ValueError(f"{question.get('id')}-savolda to‘g‘ri javob indeksi noto‘g‘ri.")

    prefix = "🧪 SINOV VIKTORINASI\n\n" if is_test else ""
    poll_question = f"{prefix}{question['topic']}\n\n{question['question']}"
    if len(poll_question) > 300:
        raise ValueError(f"{question.get('id')}-savol Telegram uchun 300 belgidan uzun.")
    if any(not isinstance(option, str) or not 1 <= len(option) <= 100 for option in options):
        raise ValueError(f"{question.get('id')}-savol variantlari 1–100 belgi oralig‘ida bo‘lishi kerak.")

    explanation = str(question.get("explanation", f"To‘g‘ri javob: {options[correct_option_id]}"))[:200]

    archive, archive_sha = get_archive()
    date_key = now.date().isoformat()
    already_sent = any(
        item.get("date") == date_key and item.get("time") == target_time
        for item in archive
    )
    if already_sent:
        logging.info("%s %s uchun savol avval yuborilgan. Takror yuborilmadi.", date_key, target_time)
        return

    logging.info(
        "Telegramga yuborish boshlandi: savol_id=%s, kanal=%s, sinov=%s",
        question.get("id"),
        CHANNEL_ID,
        is_test,
    )

    async with Bot(token) as bot:
        message = await bot.send_poll(
            chat_id=CHANNEL_ID,
            question=poll_question,
            options=options,
            type="quiz",
            correct_option_id=correct_option_id,
            is_anonymous=True,
            explanation=explanation,
        )

    if not message or not message.message_id:
        raise RuntimeError("Telegram API xabar ID qaytarmadi; post yuborilgani tasdiqlanmadi.")

    channel_username = CHANNEL_ID.lstrip("@")
    post_url = f"https://t.me/{channel_username}/{message.message_id}"
    archive.append({
        "date": date_key,
        "time": target_time,
        "topic": question["topic"],
        "question": question["question"],
        "url": post_url,
        "message_id": message.message_id,
        "day": day_number,
        "question_id": question["id"],
        "test": is_test,
    })
    save_archive(archive, archive_sha)

    logging.info("TELEGRAMGA MUVAFFAQIYATLI YUBORILDI: %s", post_url)


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())

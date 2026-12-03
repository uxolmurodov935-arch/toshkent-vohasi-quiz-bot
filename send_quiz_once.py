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
TASHKENT_TZ = ZoneInfo("Asia/Tashkent")

# 150 savol = 30 kun x 5 savol.
START_DATE = date(2026, 12, 3)
TOTAL_DAYS = 30

# GitHub Actions cron UTC vaqti; Toshkent UTC+5.
# 04:00 UTC=09:00, 06:00=11:00, 09:00=14:00,
# 11:00=16:00, 13:00=18:00.
CRON_TO_SLOT = {
    "0 4 * * *": 0,
    "0 6 * * *": 1,
    "0 9 * * *": 2,
    "0 11 * * *": 3,
    "0 13 * * *": 4,
}
SLOT_HOURS = (9, 11, 14, 16, 18)

GITHUB_REPOSITORY = os.getenv(
    "GITHUB_REPOSITORY",
    "uxolmurodov935-arch/toshkent-vohasi-quiz-bot",
).strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()


def github_api_request(url, method="GET", payload=None):
    """GitHub Contents API bilan xavfsiz so‘rov almashadi."""
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "toshkent-vohasi-quiz-bot",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")

    request = urllib.request.Request(
        url=url,
        data=body,
        headers=headers,
        method=method,
    )
    with urllib.request.urlopen(request, timeout=20) as response:
        response_text = response.read().decode("utf-8")
        return json.loads(response_text) if response_text else {}


def load_archive():
    """archive.json faylini o‘qiydi; arxiv xatosi post yuborishga xalaqit bermaydi."""
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q: arxiv o‘qilmaydi va yangilanmaydi.")
        return [], None

    url = (
        "https://api.github.com/repos/"
        f"{GITHUB_REPOSITORY}/contents/archive.json"
    )

    try:
        response = github_api_request(url)
        file_sha = response.get("sha")
        encoded = response.get("content", "")
        decoded = base64.b64decode(encoded).decode("utf-8")
        data = json.loads(decoded) if decoded.strip() else []

        if isinstance(data, list):
            return data, file_sha

        logging.warning("archive.json ro‘yxat emas; bo‘sh arxivdan boshlaymiz.")
        return [], file_sha

    except urllib.error.HTTPError as error:
        if error.code == 404:
            logging.info("archive.json topilmadi; birinchi arxiv yaratiladi.")
            return [], None
        logging.warning("GitHub arxivini o‘qish xatosi: %s", error)
        return [], None

    except Exception:
        logging.exception("GitHub arxivini o‘qib bo‘lmadi.")
        return [], None


def save_archive(archive, file_sha):
    """Post yuborilgandan keyin arxivni saqlaydi."""
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q: Telegram posti yuborildi, arxiv saqlanmadi.")
        return

    url = (
        "https://api.github.com/repos/"
        f"{GITHUB_REPOSITORY}/contents/archive.json"
    )
    file_bytes = json.dumps(
        archive,
        ensure_ascii=False,
        indent=2,
    ).encode("utf-8")

    payload = {
        "message": "Update Toshkent Vohasi quiz archive",
        "content": base64.b64encode(file_bytes).decode("ascii"),
    }
    if file_sha:
        payload["sha"] = file_sha

    try:
        github_api_request(url, method="PUT", payload=payload)
        logging.info("archive.json muvaffaqiyatli yangilandi.")
    except Exception:
        # Telegramga yuborilgan post arxivdagi xato sabab bekor qilinmaydi.
        logging.exception("Telegram posti yuborildi, ammo archive.json saqlanmadi.")


def select_question(now):
    """
    Qo‘lda TEST_MODE=true bo‘lsa 1-savolni yuboradi.
    Schedule triggerida sana va UTC cron bo‘yicha kerakli savolni tanlaydi.
    """
    test_mode = os.getenv("TEST_MODE", "false").strip().lower() in {
        "1", "true", "yes", "on"
    }
    cron_value = os.getenv("SCHEDULE_CRON", "").strip()

    if test_mode and not cron_value:
        logging.info("SINOV REJIMI: savollar bazasidagi 1-savol tanlandi.")
        return {
            "question_index": 0,
            "day_number": None,
            "slot_number": None,
            "scheduled_time": "TEST-" + now.strftime("%Y%m%d-%H%M%S"),
            "is_test": True,
        }

    day_number = (now.date() - START_DATE).days + 1
    if day_number < 1 or day_number > TOTAL_DAYS:
        logging.info(
            "Viktorina davri faol emas. Boshlanish sanasi: %s.",
            START_DATE.isoformat(),
        )
        return None

    slot_number = CRON_TO_SLOT.get(cron_value)
    if slot_number is None:
        logging.error(
            "SCHEDULE_CRON tanilmadi: %r. Workflow cron jadvalini tekshiring.",
            cron_value,
        )
        return None

    question_index = (day_number - 1) * 5 + slot_number
    if question_index < 0 or question_index >= len(QUESTIONS):
        raise IndexError(
            f"Savol indeksi {question_index}; savollar soni {len(QUESTIONS)}."
        )

    return {
        "question_index": question_index,
        "day_number": day_number,
        "slot_number": slot_number + 1,
        "scheduled_time": f"{SLOT_HOURS[slot_number]:02d}:00",
        "is_test": False,
    }


async def send_quiz():
    """Tanlangan savolni Telegram kanaliga Quiz Poll shaklida yuboradi."""
    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token:
        raise RuntimeError(
            "BOT_TOKEN topilmadi. GitHub Secrets ichida BOT_TOKEN ni tekshiring."
        )

    if not CHANNEL_ID:
        raise RuntimeError("CHANNEL_ID bo‘sh. @toshkent_vohasi qiymatini tekshiring.")

    if not isinstance(QUESTIONS, list) or len(QUESTIONS) != 150:
        raise RuntimeError(
            "quiz_savollar_150_test.py ichida aynan 150 ta savol bo‘lishi kerak."
        )

    now = datetime.now(TASHKENT_TZ)
    selection = select_question(now)
    if selection is None:
        return

    question = QUESTIONS[selection["question_index"]]
    question_text = str(question["question"]).strip()
    topic = str(question.get("topic", "Viktorina")).strip()
    options = question["options"]
    correct_index = int(question["correct_option_id"])

    if len(options) != 4:
        raise ValueError(
            f"{question.get('id')}-savolda javob variantlari 4 ta emas."
        )
    if not 0 <= correct_index < 4:
        raise ValueError(
            f"{question.get('id')}-savolda to‘g‘ri javob indeksi xato."
        )
    if any(not isinstance(option, str) or not option.strip() for option in options):
        raise ValueError(
            f"{question.get('id')}-savolda bo‘sh yoki matn bo‘lmagan variant bor."
        )

    poll_title = f"{topic}\n\n{question_text}"
    if selection["is_test"]:
        poll_title = "🧪 SINOV VIKTORINASI\n\n" + poll_title

    if len(poll_title) > 300:
        raise ValueError(
            f"{question.get('id')}-savol Telegram so‘rov limiti (300 belgi)dan uzun."
        )
    if any(len(option) > 100 for option in options):
        raise ValueError(
            f"{question.get('id')}-savol variantlaridan biri 100 belgidan uzun."
        )

    explanation = str(
        question.get("explanation")
        or f"To‘g‘ri javob: {options[correct_index]}"
    )[:200]

    archive, archive_sha = load_archive()
    today = now.date().isoformat()
    scheduled_time = selection["scheduled_time"]

    if not selection["is_test"]:
        duplicate_exists = any(
            row.get("date") == today and row.get("time") == scheduled_time
            for row in archive
        )
        if duplicate_exists:
            logging.info(
                "%s %s savoli oldin yuborilgan; takroriy post yuborilmadi.",
                today,
                scheduled_time,
            )
            return

    logging.info(
        "Telegramga yuborish boshlandi. Savol ID: %s; kanal: %s",
        question.get("id"),
        CHANNEL_ID,
    )

    async with Bot(token=bot_token) as bot:
        message = await bot.send_poll(
            chat_id=CHANNEL_ID,
            question=poll_title,
            options=options,
            type="quiz",
            correct_option_id=correct_index,
            is_anonymous=True,
            explanation=explanation,
        )

    post_url = (
        f"https://t.me/{CHANNEL_ID.lstrip('@')}/{message.message_id}"
        if CHANNEL_ID.startswith("@")
        else ""
    )

    archive_row = {
        "date": today,
        "time": scheduled_time,
        "topic": topic,
        "question": question_text,
        "url": post_url,
        "message_id": message.message_id,
        "day": selection["day_number"],
        "slot": selection["slot_number"],
        "question_id": question.get("id"),
        "test": selection["is_test"],
    }
    archive.append(archive_row)
    save_archive(archive, archive_sha)

    logging.info("TELEGRAMGA MUVAFFAQIYATLI YUBORILDI.")
    logging.info("Telegram message_id: %s", message.message_id)
    if post_url:
        logging.info("Post havolasi: %s", post_url)


if __name__ == "__main__":
    import asyncio

    asyncio.run(send_quiz())

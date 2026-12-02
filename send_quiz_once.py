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
    format="%(asctime)s - %(levelname)s - %(message)s",
)

CHANNEL_ID = os.getenv("CHANNEL_ID", "@toshkent_vohasi").strip()
TASHKENT = ZoneInfo("Asia/Tashkent")

# 150 ta savol = 30 kun x 5 ta savol.
# Avtomatik jadval 2026-yil 3-dekabrdan boshlanadi.
START_DATE = date(2026, 12, 3)
TOTAL_DAYS = 30

# GitHub Actions cron UTC vaqtida ishlaydi.
# Toshkent UTC+5: 09:00, 11:00, 14:00, 16:00, 18:00.
CRON_SLOTS = {
    "0 4 * * *": 0,
    "0 6 * * *": 1,
    "0 9 * * *": 2,
    "0 11 * * *": 3,
    "0 13 * * *": 4,
}
MANUAL_SLOTS = {9: 0, 11: 1, 14: 2, 16: 3, 18: 4}
SLOT_HOURS = (9, 11, 14, 16, 18)

REPO = os.getenv(
    "GITHUB_REPOSITORY",
    "uxolmurodov935-arch/toshkent-vohasi-quiz-bot",
).strip()
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()


def github_request(url, method="GET", payload=None):
    """GitHub Contents API uchun so‘rov yuboradi."""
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
        body = response.read().decode("utf-8")
        return json.loads(body) if body else {}


def get_archive():
    """archive.json ro‘yxatini va GitHub SHA qiymatini oladi."""
    if not GITHUB_TOKEN:
        logging.warning("GITHUB_TOKEN yo‘q. Arxiv yangilanmaydi.")
        return [], None

    url = f"https://api.github.com/repos/{REPO}/contents/archive.json"

    try:
        existing = github_request(url)
        sha = existing.get("sha")
        encoded_content = existing.get("content", "")
        content = base64.b64decode(encoded_content).decode("utf-8")
        data = json.loads(content) if content.strip() else []

        if isinstance(data, list):
            return data, sha

        logging.warning("archive.json ro‘yxat formatida emas. Yangi bo‘sh arxiv ishlatiladi.")
        return [], sha

    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            logging.info("archive.json hali mavjud emas. Yangi arxiv yaratiladi.")
            return [], None

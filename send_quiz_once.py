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
    test_mode = os.getenv("TEST_MODE", "false").strip().lower() in {"1", "true", "yes", "on"}
    schedule = os.getenv("SCHEDULE_CRON", "").strip()

    if test_mode and not schedule:
        # Manual GitHub Actions run: publish one explicitly marked test poll.
        question_index = 0
        day_number = 0
        target_time = f"TEST-{now.strftime('%H%M%S')}"
        is_test = True
        logging.info("SINOV REJIMI: 1-savol kanalga yuboriladi.")
    else:
        is_test = False
        day_number = (now.date() - START_DATE).days + 1
        if not 1 <= day_number <= TOTAL_DAYS:
            logging.info(
                "Viktorina davri boshlanmagan yoki tugagan. Boshlanish sanasi: %s.",
                START_DATE.isoformat(),
            )
            return

        slot = CRON_SLOTS.get(schedule)
        if slot is None:
            slot = MANUAL_SLOTS.get(now.hour)
            if slot is None:
                logging.info("Qo‘lda oddiy viktorina yuborish uchun Toshkent vaqti: 09:00, 11:00, 14:00, 16:00 yoki 18:00.")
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

    prefix = "🧪 SINOV VIKTORINASI\\n\\n" if is_test else ""
    poll_question = f"{prefix}{q['topic']}\\n\\n{q['question']}"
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
        "day": day_number if not is_test else None,
        "slot": (slot + 1) if not is_test else None,
        "question_id": q["id"],
        "test": is_test,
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

import os
import json
import html
import time
import requests

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CHANNEL_ID = "@MakimaPetClub"

API_URL = "https://danbooru.donmai.us/posts.json"
SEARCH_TAGS = "makima_(chainsaw_man) rating:gsqe"

SEEN_FILE = "seen_posts.json"
ARCHIVE_FILE = "archive_cursor.json"
OFFSET_FILE = "telegram_offset.json"
LAST_SEARCH_FILE = "last_search.json"

SEARCH_INTERVAL = 60 * 60


def load_json(filename, default):
    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f)


def telegram(method, data):
    url = f"https://api.telegram.org/bot{TOKEN}/{method}"
    response = requests.post(url, json=data, timeout=40)
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result)

    return result["result"]


def fetch_posts(page):
    response = requests.get(
        API_URL,
        params={
            "tags": SEARCH_TAGS,
            "limit": 10,
            "page": page,
        },
        headers={"User-Agent": "MakimaArtCollector/1.0"},
        timeout=30,
    )
    response.raise_for_status()
    return response.json()


def send_posts(posts, seen):
    sent = 0

    for post in posts:
        post_id = str(post.get("id"))

        if not post_id or post_id == "None" or post_id in seen:
            continue

        image_url = post.get("file_url")
        if not image_url:
            continue

        artist = ", ".join(
            post.get("tag_string_artist", "").split()
        )
        source = post.get("source") or "ثبت نشده"

        caption = (
            "🌸 آرت جدید ماکیما\n\n"
            f"🎨 هنرمند: {artist or 'نامشخص'}\n"
            f"🔗 منبع: {source}\n"
            f"🆔 شناسه: {post_id}\n\n"
            "برای انتشار، تأیید یا رد کن."
        )

        keyboard = {
            "inline_keyboard": [[
                {
                    "text": "✅ تأیید",
                    "callback_data": f"approve_{post_id}"
                },
                {
                    "text": "❌ رد",
                    "callback_data": f"reject_{post_id}"
                }
            ]]
        }

        try:
            telegram("sendPhoto", {
                "chat_id": ADMIN_ID,
                "photo": image_url,
                "caption": caption,
                "reply_markup": keyboard,
            })

            seen.add(post_id)
            save_json(SEEN_FILE, list(seen))
            sent += 1

        except Exception as e:
            print(f"خطا در ارسال آرت {post_id}: {e}")

    return sent


def search_art():
    seen = set(load_json(SEEN_FILE, []))
    archive = load_json(ARCHIVE_FILE, {})
    cursor = archive.get("before_id")

    posts = fetch_posts("1")
    sent = send_posts(posts, seen)

    if sent:
        print(f"{sent} آرت جدید ارسال شد.")

        if cursor is None:
            ids = [
                int(p["id"]) for p in posts
                if p.get("id")
            ]
            if ids:
                save_json(ARCHIVE_FILE, {
                    "before_id": min(ids)
                })

        return

    if cursor is None:
        ids = [
            int(x) for x in seen
            if str(x).isdigit()
        ]

        if not ids:
            ids = [
                int(p["id"]) for p in posts
                if p.get("id")
            ]

        if not ids:
            print("شناسه‌ای برای شروع آرشیو وجود ندارد.")
            return

        cursor = min(ids)

    old_posts = fetch_posts(f"b{cursor}")

    if not old_posts:
        print("آرت قدیمی‌تری پیدا نشد.")
        return

    old_ids = [
        int(p["id"]) for p in old_posts
        if p.get("id")
    ]

    sent = send_posts(old_posts, seen)

    if old_ids:
        save_json(ARCHIVE_FILE, {
            "before_id": min(old_ids)
        })

    print(f"آرشیو بررسی شد؛ {sent} آرت ارسال شد.")


def process_callback(update):
    query = update.get("callback_query")
    if not query:
        return

    query_id = query["id"]
    user_id = query["from"]["id"]

    if user_id != ADMIN_ID:
        telegram("answerCallbackQuery", {
            "callback_query_id": query_id,
            "text": "اجازه دسترسی نداری."
        })
        return

    message = query.get("message")
    if not message:
        return

    action, post_id = query["data"].split("_", 1)

    if action == "approve":
        lines = (message.get("caption") or "").splitlines()

        artist = next(
            (
                line.split("🎨 هنرمند: ", 1)[1]
                for line in lines
                if line.startswith("🎨 هنرمند: ")
            ),
            "نامشخص"
        )

        source = next(
            (
                line.split("🔗 منبع: ", 1)[1]
                for line in lines
                if line.startswith("🔗 منبع: ")
            ),
            "ثبت نشده"
        )

        if source.startswith(("https://", "http://")):
            source_line = (
                f'<a href="{html.escape(source, quote=True)}">'
                'Source</a>'
            )
        else:
            source_line = "منبع ثبت نشده"

        caption = (
            f"🎨 Artist: {html.escape(artist)}\n\n"
            f"🔗 {source_line}\n\n"
            "#Makima #ChainsawMan"
        )

        telegram("sendPhoto", {
            "chat_id": CHANNEL_ID,
            "photo": message["photo"][-1]["file_id"],
            "caption": caption,
            "parse_mode": "HTML",
        })

        status = "✅ این آرت در کانال منتشر شد."

    elif action == "reject":
        status = "❌ این آرت رد شد."

    else:
        return

    telegram("editMessageCaption", {
        "chat_id": message["chat"]["id"],
        "message_id": message["message_id"],
        "caption": status,
    })

    telegram("answerCallbackQuery", {
        "callback_query_id": query_id,
        "text": "انجام شد."
    })

    print(f"بررسی آرت {post_id}: {action}")


def check_updates():
    offset_data = load_json(OFFSET_FILE, {})
    offset = offset_data.get("offset")

    for _ in range(5):
        params = {
            "timeout": 0,
            "allowed_updates": json.dumps(["callback_query"]),
        }

        if offset is not None:
            params["offset"] = offset

        response = requests.get(
            f"https://api.telegram.org/bot{TOKEN}/getUpdates",
            params=params,
            timeout=30,
        )
        response.raise_for_status()
        updates = response.json()["result"]

        if not updates:
            break

        for update in updates:
            process_callback(update)
            offset = update["update_id"] + 1

            save_json(OFFSET_FILE, {
                "offset": offset
            })


def main():
    print("Makima Art Collector started.")

    check_updates()

    last_search = load_json(LAST_SEARCH_FILE, {})
    last_time = last_search.get("timestamp", 0)

    if time.time() - last_time >= SEARCH_INTERVAL:
        search_art()

        save_json(LAST_SEARCH_FILE, {
            "timestamp": int(time.time())
        })

    print("Task completed.")


if __name__ == "__main__":
    main()
    

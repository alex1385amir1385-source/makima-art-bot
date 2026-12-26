import os
import json
import html
import requests

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = int(os.environ["ADMIN_ID"])
CHANNEL_ID = "@MakimaPetClub"

TG_API = f"https://api.telegram.org/bot{TOKEN}"
DANBOORU_API = "https://danbooru.donmai.us/posts.json"

SEARCH_TAGS = "makima_(chainsaw_man) rating:gsqe"
LIMIT = 10

SEEN_FILE = "seen_posts.json"
ARCHIVE_FILE = "archive_cursor.json"
OFFSET_FILE = "telegram_offset.json"


def load_json(filename, default):
    try:
        with open(filename, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def save_json(filename, data):
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f)


def tg(method, data):
    response = requests.post(
        f"{TG_API}/{method}",
        json=data,
        timeout=40,
    )
    response.raise_for_status()
    result = response.json()

    if not result.get("ok"):
        raise RuntimeError(result.get("description", "Telegram API error"))

    return result["result"]


def fetch_posts(page="1"):
    response = requests.get(
        DANBOORU_API,
        params={
            "tags": SEARCH_TAGS,
            "limit": LIMIT,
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
                    "callback_data": f"approve_{post_id}",
                },
                {
                    "text": "❌ رد",
                    "callback_data": f"reject_{post_id}",
                },
            ]]
        }

        try:
            tg("sendPhoto", {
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
            continue

    return sent


def get_line(caption, prefix, default):
    for line in caption.splitlines():
        if line.startswith(prefix):
            return line.split(prefix, 1)[1]
    return default


def process_callback(query):
    user_id = query["from"]["id"]
    callback_id = query["id"]

    if user_id != ADMIN_ID:
        tg("answerCallbackQuery", {
            "callback_query_id": callback_id,
            "text": "اجازه دسترسی نداری.",
            "show_alert": True,
        })
        return

    tg("answerCallbackQuery", {
        "callback_query_id": callback_id,
    })

    action, post_id = query["data"].split("_", 1)
    message = query["message"]
    chat_id = message["chat"]["id"]
    message_id = message["message_id"]

    if action == "approve":
        caption = message.get("caption", "")
        artist = get_line(
            caption, "🎨 هنرمند: ", "نامشخص"
        )
        source = get_line(
            caption, "🔗 منبع: ", "ثبت نشده"
        )

        if source.startswith(("https://", "http://")):
            source_line = (
                f'<a href="{html.escape(source, quote=True)}">'
                "Source</a>"
            )
        else:
            source_line = "منبع ثبت نشده"

        channel_caption = (
            f"🎨 Artist: {html.escape(artist)}\n\n"
            f"🔗 {source_line}\n\n"
            "#Makima #ChainsawMan"
        )

        photo_id = message["photo"][-1]["file_id"]

        tg("sendPhoto", {
            "chat_id": CHANNEL_ID,
            "photo": photo_id,
            "caption": channel_caption,
            "parse_mode": "HTML",
        })

        final_caption = "✅ این آرت در کانال منتشر شد."

    elif action == "reject":
        final_caption = "❌ این آرت رد شد."

    else:
        return

    tg("editMessageCaption", {
        "chat_id": chat_id,
        "message_id": message_id,
        "caption": final_caption,
        "reply_markup": {"inline_keyboard": []},
    })


def process_updates():
    state = load_json(OFFSET_FILE, {"offset": 0})
    offset = state.get("offset", 0)

    updates = tg("getUpdates", {
        "offset": offset,
        "timeout": 0,
        "allowed_updates": ["message", "callback_query"],
    })

    for update in updates:
        try:
            if "callback_query" in update:
                process_callback(update["callback_query"])

            elif "message" in update:
                message = update["message"]
                text = message.get("text", "")

                if text.startswith("/start"):
                    tg("sendMessage", {
                        "chat_id": message["chat"]["id"],
                        "text": "سلام! 🤖\nربات جمع‌آوری آرت ماکیما فعاله.",
                    })

            offset = update["update_id"] + 1
            save_json(OFFSET_FILE, {"offset": offset})

        except Exception as e:
            print(f"خطا در پردازش پیام تلگرام: {e}")
            break


def search_art():
    seen = set(load_json(SEEN_FILE, []))
    archive = load_json(ARCHIVE_FILE, {})
    cursor = archive.get("before_id")

    posts = fetch_posts("1")
    sent = send_posts(posts, seen)

    if sent:
        print(f"{sent} آرت جدید برای بررسی ارسال شد.")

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
            int(x) for x in seen if str(x).isdigit()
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
        print("آرت قدیمی‌تری در آرشیو پیدا نشد.")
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

    print(f"آرشیو بررسی شد؛ {sent} آرت برای بررسی ارسال شد.")


def main():
    print("Makima Art Bot started.")

    try:
        process_updates()
    except Exception as e:
        print(f"خطا در دریافت پیام‌ها: {e}")

    try:
        search_art()
    except Exception as e:
        print(f"خطا در جست‌وجوی آرت: {e}")


if __name__ == "__main__":
    main()

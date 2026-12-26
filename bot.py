import os
import json
import html
import aiohttp

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = 5566048988
CHANNEL_ID = "@MakimaPetClub"

API_URL = "https://danbooru.donmai.us/posts.json"
SEARCH_TAGS = "makima_(chainsaw_man) rating:gsqe"
SEARCH_INTERVAL = 60 * 60
SEEN_FILE = "seen_posts.json"
ARCHIVE_FILE = "archive_cursor.json"


def load_seen():
    try:
        with open(SEEN_FILE, "r", encoding="utf-8") as f:
            return set(json.load(f))
    except (FileNotFoundError, json.JSONDecodeError):
        return set()


def save_seen(seen):
    with open(SEEN_FILE, "w", encoding="utf-8") as f:
        json.dump(list(seen), f)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "سلام! 🤖\n"
        "ربات جمع‌آوری آرت ماکیما فعاله."
    )



def load_archive_cursor():
    try:
        with open(ARCHIVE_FILE, "r", encoding="utf-8") as f:
            return json.load(f).get("before_id")
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def save_archive_cursor(cursor):
    with open(ARCHIVE_FILE, "w", encoding="utf-8") as f:
        json.dump({"before_id": cursor}, f)


async def fetch_posts(session, page):
    params = {
        "tags": SEARCH_TAGS,
        "limit": 10,
        "page": page,
    }
    async with session.get(
        API_URL,
        params=params,
        timeout=aiohttp.ClientTimeout(total=30),
    ) as response:
        response.raise_for_status()
        return await response.json()


async def send_posts(posts, seen, context):
    sent = 0

    for post in posts:
        post_id = str(post.get("id"))

        if not post_id or post_id == "None" or post_id in seen:
            continue

        image_url = post.get("file_url")
        if not image_url:
            continue

        artist = ", ".join(post.get("tag_string_artist", "").split())
        source = post.get("source") or "ثبت نشده"

        caption = (
            "🌸 آرت جدید ماکیما\n\n"
            f"🎨 هنرمند: {artist or 'نامشخص'}\n"
            f"🔗 منبع: {source}\n"
            f"🆔 شناسه: {post_id}\n\n"
            "برای انتشار، تأیید یا رد کن."
        )

        keyboard = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("✅ تأیید", callback_data=f"approve_{post_id}"),
                InlineKeyboardButton("❌ رد", callback_data=f"reject_{post_id}"),
            ]
        ])

        try:
            await context.bot.send_photo(
                chat_id=ADMIN_ID,
                photo=image_url,
                caption=caption,
                reply_markup=keyboard,
            )
        except Exception as e:
            print(f"خطا در ارسال آرت {post_id}: {e}")
            break

        seen.add(post_id)
        save_seen(seen)
        sent += 1

    return sent


async def search_art(context: ContextTypes.DEFAULT_TYPE):
    seen = load_seen()
    cursor = load_archive_cursor()

    async with aiohttp.ClientSession(
        headers={"User-Agent": "MakimaArtCollector/1.0"}
    ) as session:

        # اول جدیدترین آرت‌ها
        posts = await fetch_posts(session, "1")
        sent = await send_posts(posts, seen, context)

        if sent:
            print(f"{sent} آرت جدید برای بررسی ارسال شد.")
            if cursor is None:
                ids = [int(p["id"]) for p in posts if p.get("id")]
                if ids:
                    save_archive_cursor(min(ids))
            return

        # اگر آرت جدیدی نبود، سراغ آرشیو قدیمی‌تر برو
        if cursor is None:
            ids = [int(x) for x in seen if str(x).isdigit()]
            if not ids:
                ids = [int(p["id"]) for p in posts if p.get("id")]
            if not ids:
                print("هنوز شناسه‌ای برای شروع آرشیو وجود ندارد.")
                return
            cursor = min(ids)

        old_posts = await fetch_posts(session, f"b{cursor}")

        if not old_posts:
            print("آرت قدیمی‌تری در آرشیو پیدا نشد.")
            return

        old_ids = [int(p["id"]) for p in old_posts if p.get("id")]
        sent = await send_posts(old_posts, seen, context)

        # فقط پس از پردازش موفق صفحه، نقطه آرشیو جلو می‌رود
        save_archive_cursor(min(old_ids))

        print(f"آرشیو بررسی شد؛ {sent} آرت برای بررسی ارسال شد.")


async def review_art(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query

    if query.from_user.id != ADMIN_ID:
        await query.answer("اجازه دسترسی نداری.")
        return

    await query.answer()

    action, post_id = query.data.split("_", 1)

    if action == "approve":
        lines = (query.message.caption or "").splitlines()

        artist = next(
            (line.split("🎨 هنرمند: ", 1)[1] for line in lines
             if line.startswith("🎨 هنرمند: ")),
            "نامشخص"
        )

        source = next(
            (line.split("🔗 منبع: ", 1)[1] for line in lines
             if line.startswith("🔗 منبع: ")),
            "ثبت نشده"
        )

        if source.startswith(("https://", "http://")):
            source_line = f'<a href="{html.escape(source, quote=True)}">Source</a>'
        else:
            source_line = "منبع ثبت نشده"

        caption = (
            f"🎨 Artist: {html.escape(artist)}\n\n"
            f"🔗 {source_line}\n\n"
            "#Makima #ChainsawMan"
        )

        await context.bot.send_photo(
            chat_id=CHANNEL_ID,
            photo=query.message.photo[-1].file_id,
            caption=caption,
            parse_mode="HTML",
        )

        await query.edit_message_caption(
            caption="✅ این آرت در کانال منتشر شد."
        )
    else:
        await query.edit_message_caption(
            caption="❌ این آرت رد شد."
        )


async def error_handler(update, context):
    print(f"خطا: {context.error}")


def main():
    if not TOKEN:
        raise RuntimeError("BOT_TOKEN is missing!")

    app = Application.builder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CallbackQueryHandler(review_art))
    app.add_error_handler(error_handler)

    app.job_queue.run_repeating(
        search_art,
        interval=SEARCH_INTERVAL,
        first=10,
    )

    print("Makima Art Collector is running...")
    app.run_polling()


if __name__ == "__main__":
    main()

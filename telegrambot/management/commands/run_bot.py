from decimal import Decimal, InvalidOperation
import os

from asgiref.sync import sync_to_async
from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.db import models
from django.conf import settings
from django.core.files import File

from telegram import Update, ReplyKeyboardMarkup
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ConversationHandler,
    ContextTypes,
    filters,
)

from items.models import Category, Item
from telegrambot.models import TelegramProfile


TOKEN = "8466022214:AAFhsilmMfV0q3mGol0iG8prICzOWrU1eDI"


# ===== STATES =====
SEARCH = 1
CREATE_NAME = 2
CREATE_DESCRIPTION = 3
CREATE_PRICE = 4
CREATE_CATEGORY = 5
CREATE_IS_BOOK = 6
CREATE_BOOK_LINK = 7
CREATE_PHONE = 8
CREATE_LOCATION = 9
CREATE_IMAGE = 10


# ===== MENUS =====
def main_menu():
    return ReplyKeyboardMarkup(
        [
            ["📚 Kategoriyalar", "🔎 Qidiruv"],
            ["➕ E’lon joylash", "📦 Mening e’lonlarim"],
            ["❌ Bekor qilish"],
        ],
        resize_keyboard=True
    )


async def categories_keyboard():
    cats = await sync_to_async(lambda: list(Category.objects.all()), thread_sensitive=True)()

    rows = []
    temp = []

    for cat in cats:
        temp.append(cat.name)
        if len(temp) == 2:
            rows.append(temp)
            temp = []

    if temp:
        rows.append(temp)

    rows.append(["⬅️ Orqaga"])
    return ReplyKeyboardMarkup(rows, resize_keyboard=True)


# ===== DB HELPERS =====
async def get_or_create_telegram_user(update: Update):
    tg_user = update.effective_user
    telegram_id = tg_user.id
    telegram_username = tg_user.username
    full_name = f"{tg_user.first_name or ''} {tg_user.last_name or ''}".strip()

    profile = await sync_to_async(
        lambda: TelegramProfile.objects.filter(telegram_id=telegram_id).select_related("user").first(),
        thread_sensitive=True
    )()

    if profile:
        return profile.user

    username = f"tg_{telegram_id}"

    user, created = await sync_to_async(
        lambda: User.objects.get_or_create(
            username=username,
            defaults={
                "first_name": tg_user.first_name or "",
                "last_name": tg_user.last_name or "",
            }
        ),
        thread_sensitive=True
    )()

    await sync_to_async(
        lambda: TelegramProfile.objects.get_or_create(
            user=user,
            defaults={
                "telegram_id": telegram_id,
                "telegram_username": telegram_username,
                "full_name": full_name,
            }
        ),
        thread_sensitive=True
    )()

    return user


async def get_category_by_name(name: str):
    return await sync_to_async(
        lambda: Category.objects.filter(name__iexact=name).first(),
        thread_sensitive=True
    )()


async def get_items_by_category(category):
    return await sync_to_async(
        lambda: list(
            Item.objects.filter(category=category, is_sold=False)
            .select_related("category", "created_by")
            .order_by("-created_at")[:10]
        ),
        thread_sensitive=True
    )()


async def search_items(keyword: str):
    return await sync_to_async(
        lambda: list(
            Item.objects.filter(is_sold=False)
            .filter(
                models.Q(name__icontains=keyword) |
                models.Q(description__icontains=keyword) |
                models.Q(category__name__icontains=keyword) |
                models.Q(location__icontains=keyword)
            )
            .select_related("category", "created_by")
            .order_by("-created_at")[:10]
        ),
        thread_sensitive=True
    )()


async def get_user_items(user):
    return await sync_to_async(
        lambda: list(
            Item.objects.filter(created_by=user)
            .select_related("category", "created_by")
            .order_by("-created_at")[:10]
        ),
        thread_sensitive=True
    )()


async def create_item_in_db(context_user_data, user, tg_username):
    category = await sync_to_async(
        lambda: Category.objects.get(id=context_user_data["item_category_id"]),
        thread_sensitive=True
    )()

    item = await sync_to_async(
        lambda: Item.objects.create(
            name=context_user_data["item_name"],
            description=context_user_data["item_description"],
            price=context_user_data["item_price"],
            category=category,
            created_by=user,
            is_book=context_user_data["is_book"],
            book_link=context_user_data.get("book_link") or "https://nuri.iksi.or.kr/",
            phone=context_user_data.get("phone"),
            location=context_user_data.get("location"),
            telegram_username=tg_username,
        ),
        thread_sensitive=True
    )()

    return item


async def save_item_image(item, temp_path):
    def _save():
        with open(temp_path, "rb") as f:
            item.img.save(os.path.basename(temp_path), File(f), save=True)

    await sync_to_async(_save, thread_sensitive=True)()


async def delete_item(item):
    await sync_to_async(item.delete, thread_sensitive=True)()


# ===== DISPLAY =====
async def send_items_list(update: Update, items, title="E’lonlar"):
    if not items:
        await update.message.reply_text("Hech narsa topilmadi.")
        return

    await update.message.reply_text(f"📋 {title}")

    for item in items:
        text = (
            f"📌 {item.name}\n"
            f"💰 Narx: {item.price}\n"
            f"🗂 Kategoriya: {item.category.name}\n"
            f"📚 Kitob: {'Ha' if item.is_book else 'Yo‘q'}\n"
            f"📍 Joylashuv: {item.location or 'Kiritilmagan'}\n"
            f"📞 Telefon: {item.phone or 'Kiritilmagan'}\n"
            f"👤 Telegram: @{item.telegram_username if item.telegram_username else 'yoq'}\n"
            f"📝 {item.description[:500]}\n"
        )

        if item.is_book and item.book_link:
            text += f"🔗 Kitob linki: {item.book_link}\n"

        text += f"🕒 Sana: {item.created_at.strftime('%Y-%m-%d %H:%M')}"

        if item.img:
            try:
                await update.message.reply_photo(photo=item.img.path, caption=text)
            except Exception:
                await update.message.reply_text(text)
        else:
            await update.message.reply_text(text)


# ===== COMMANDS =====
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await get_or_create_telegram_user(update)

    await update.message.reply_text(
        "Salom bro 👋\n\n"
        "Bot orqali e’lonlarni ko‘rish, qidirish va yangi e’lon joylash mumkin.",
        reply_markup=main_menu()
    )


async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Bekor qilindi.", reply_markup=main_menu())
    return ConversationHandler.END


# ===== MENU =====
async def menu_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text

    if text == "📚 Kategoriyalar":
        await update.message.reply_text(
            "Kategoriyani tanlang:",
            reply_markup=await categories_keyboard()
        )
        return

    elif text == "📦 Mening e’lonlarim":
        user = await get_or_create_telegram_user(update)
        items = await get_user_items(user)
        await send_items_list(update, items, "Mening e’lonlarim")
        return

    elif text == "❌ Bekor qilish":
        context.user_data.clear()
        await update.message.reply_text("Asosiy menyu:", reply_markup=main_menu())
        return

    elif text == "🔎 Qidiruv":
        await update.message.reply_text(
            "Qidiruv uchun kalit so‘z yuboring:",
            reply_markup=ReplyKeyboardMarkup([["❌ Bekor qilish"]], resize_keyboard=True)
        )
        return SEARCH

    elif text == "➕ E’lon joylash":
        await get_or_create_telegram_user(update)
        await update.message.reply_text(
            "E’lon nomini yuboring:",
            reply_markup=ReplyKeyboardMarkup([["❌ Bekor qilish"]], resize_keyboard=True)
        )
        return CREATE_NAME

    elif text == "⬅️ Orqaga":
        await update.message.reply_text("Asosiy menyu:", reply_markup=main_menu())
        return

    else:
        category = await get_category_by_name(text)
        if category:
            items = await get_items_by_category(category)
            await send_items_list(update, items, category.name)
            return

        await update.message.reply_text("Tushunmadim. Menyudan tanla 🙂", reply_markup=main_menu())
        return


# ===== SEARCH =====
async def search_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    items = await search_items(text)
    await send_items_list(update, items, "Qidiruv natijalari")
    await update.message.reply_text("Asosiy menyu:", reply_markup=main_menu())
    return ConversationHandler.END


# ===== CREATE FLOW =====
async def create_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    context.user_data["item_name"] = text
    await update.message.reply_text("Tavsif yuboring:")
    return CREATE_DESCRIPTION


async def create_description(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    context.user_data["item_description"] = text
    await update.message.reply_text("Narx yuboring. Masalan: 15000 yoki 25.50")
    return CREATE_PRICE


async def create_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    try:
        price = Decimal(text)
    except (InvalidOperation, ValueError):
        await update.message.reply_text("Narx noto‘g‘ri. Masalan: 15000")
        return CREATE_PRICE

    context.user_data["item_price"] = price
    await update.message.reply_text(
        "Kategoriyani tanlang:",
        reply_markup=await categories_keyboard()
    )
    return CREATE_CATEGORY


async def create_category(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    category = await get_category_by_name(text)
    if not category:
        await update.message.reply_text("Bunday kategoriya topilmadi. Tugmadan tanla.")
        return CREATE_CATEGORY

    context.user_data["item_category_id"] = category.id
    await update.message.reply_text(
        "Bu kitobmi?",
        reply_markup=ReplyKeyboardMarkup([["Ha", "Yo‘q"], ["❌ Bekor qilish"]], resize_keyboard=True)
    )
    return CREATE_IS_BOOK


async def create_is_book(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip().lower()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    if text == "ha":
        context.user_data["is_book"] = True
        await update.message.reply_text("Kitob linkini yuboring:")
        return CREATE_BOOK_LINK

    elif text in ["yo‘q", "yo'q", "yoq"]:
        context.user_data["is_book"] = False
        context.user_data["book_link"] = ""
        await update.message.reply_text("Telefon raqam yuboring:")
        return CREATE_PHONE

    else:
        await update.message.reply_text("Iltimos 'Ha' yoki 'Yo‘q' ni tanlang.")
        return CREATE_IS_BOOK


async def create_book_link(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    context.user_data["book_link"] = text
    await update.message.reply_text("Telefon raqam yuboring:")
    return CREATE_PHONE


async def create_phone(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    context.user_data["phone"] = text
    await update.message.reply_text("Joylashuvni yuboring:")
    return CREATE_LOCATION


async def create_location(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = update.message.text.strip()

    if text == "❌ Bekor qilish":
        return await cancel(update, context)

    context.user_data["location"] = text
    await update.message.reply_text(
        "Rasm yuboring yoki 'skip' deb yozing.",
        reply_markup=ReplyKeyboardMarkup([["skip"], ["❌ Bekor qilish"]], resize_keyboard=True)
    )
    return CREATE_IMAGE


async def create_image(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = await get_or_create_telegram_user(update)
    tg_username = update.effective_user.username or ""

    item = await create_item_in_db(context.user_data, user, tg_username)

    if update.message.photo:
        photo = update.message.photo[-1]
        file = await photo.get_file()

        os.makedirs(os.path.join(settings.MEDIA_ROOT, "item_images"), exist_ok=True)
        temp_path = os.path.join(settings.MEDIA_ROOT, "item_images", f"tg_{item.id}.jpg")

        await file.download_to_drive(temp_path)
        await save_item_image(item, temp_path)

    elif update.message.text and update.message.text.lower() == "skip":
        pass

    elif update.message.text == "❌ Bekor qilish":
        await delete_item(item)
        return await cancel(update, context)

    else:
        await delete_item(item)
        await update.message.reply_text("Rasm yubor yoki 'skip' deb yoz.")
        return CREATE_IMAGE

    await update.message.reply_text(
        "E’lon muvaffaqiyatli joylandi ✅",
        reply_markup=main_menu()
    )

    context.user_data.clear()
    return ConversationHandler.END


# ===== ERROR HANDLER =====
async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    print("Exception while handling an update:", context.error)


# ===== COMMAND CLASS =====
class Command(BaseCommand):
    help = "Telegram botni ishga tushiradi"

    def handle(self, *args, **options):
        app = Application.builder().token(TOKEN).build()

        conv_handler = ConversationHandler(
            entry_points=[
                MessageHandler(filters.Regex("^🔎 Qidiruv$"), menu_handler),
                MessageHandler(filters.Regex("^➕ E’lon joylash$"), menu_handler),
            ],
            states={
                SEARCH: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, search_handler),
                ],
                CREATE_NAME: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_name),
                ],
                CREATE_DESCRIPTION: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_description),
                ],
                CREATE_PRICE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_price),
                ],
                CREATE_CATEGORY: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_category),
                ],
                CREATE_IS_BOOK: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_is_book),
                ],
                CREATE_BOOK_LINK: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_book_link),
                ],
                CREATE_PHONE: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_phone),
                ],
                CREATE_LOCATION: [
                    MessageHandler(filters.TEXT & ~filters.COMMAND, create_location),
                ],
                CREATE_IMAGE: [
                    MessageHandler(filters.PHOTO | (filters.TEXT & ~filters.COMMAND), create_image),
                ],
            },
            fallbacks=[
                CommandHandler("cancel", cancel),
                MessageHandler(filters.Regex("^❌ Bekor qilish$"), cancel),
            ],
        )

        app.add_error_handler(error_handler)
        app.add_handler(CommandHandler("start", start))
        app.add_handler(conv_handler)
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, menu_handler))

        self.stdout.write(self.style.SUCCESS("Bot ishga tushdi..."))
        app.run_polling()
import logging
from datetime import datetime
from html import escape
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Update)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters)
import news_api
import storage
from config import BOT_TOKEN, NEWS_API_KEY

MAX_MESSAGE_LEN = 3500
MAX_DESC_LEN = 200
MAX_QUERY_LEN = 300
HELP_TEXT = (
    "Команды:\n"
    "/news — свежие новости по вашим настройкам\n"
    "/search <текст> — поиск, например: /search космос\n"
    "/settings — страна, категория и количество новостей\n"
    "/help — эта справка\n\n"
    "Можно просто отправить текст — бот поищет новости по нему."
)
COUNTRY_LABELS = {"ru": "Россия", "us": "США", "de": "Германия"}
CATEGORY_LABELS = {
    "general": "Общие",
    "technology": "Технологии",
    "sports": "Спорт",
    "business": "Бизнес",
    "science": "Наука",
}


def settings_text(settings: dict) -> str:
    """Текст сообщения с текущими настройками"""
    return (
        "Текущие настройки:\n"
        f"Страна: {COUNTRY_LABELS[settings['country']]}\n"
        f"Категория: {CATEGORY_LABELS[settings['category']]}\n"
        f"Новостей за раз: {settings['count']}\n\n"
        "Ряды кнопок: страна, категория, количество."
    )


def settings_keyboard() -> InlineKeyboardMarkup:
    """Клавиатура выбора настроек"""
    categories = list(storage.CATEGORIES)
    rows = [
        [InlineKeyboardButton(COUNTRY_LABELS[c], callback_data=f"country:{c}")
         for c in storage.COUNTRIES],
        [InlineKeyboardButton(CATEGORY_LABELS[c], callback_data=f"category:{c}")
         for c in categories[:3]],
        [InlineKeyboardButton(CATEGORY_LABELS[c], callback_data=f"category:{c}")
         for c in categories[3:]],
        [InlineKeyboardButton(str(n), callback_data=f"count:{n}")
         for n in storage.COUNTS],
    ]
    return InlineKeyboardMarkup(rows)


def format_date(value: str) -> str:
    """Дата из формата NewsAPI в UTC"""
    try:
        moment = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return moment.strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return ""


def format_article(article: dict) -> str:
    """Одна статья в виде HTML-текста для Telegram"""
    lines = [f"<b>{escape(article['title'])}</b>"]
    source = (article.get("source") or {}).get("name") or ""
    date = format_date(article.get("publishedAt") or "")
    meta = " · ".join(part for part in (escape(source), date) if part)
    if meta:
        lines.append(f"<i>{meta}</i>")

    description = (article.get("description") or "").strip()
    if len(description) > MAX_DESC_LEN:
        description = description[:MAX_DESC_LEN - 1] + "…"
    if description:
        lines.append(escape(description))

    lines.append(f'<a href="{escape(article["url"])}">Читать полностью</a>')
    return "\n".join(lines)


async def reply_html(message, text: str) -> None:
    """Отправить сообщение со ссылкой"""
    await message.reply_text(text, parse_mode="HTML")


async def send_articles(update: Update, articles: list, empty_text: str) -> None:
    """Отправить статьи, разбивая их на сообщения допустимой длины"""
    message = update.effective_message
    if not articles:
        await message.reply_text(empty_text)
        return

    chunk = ""
    for article in articles:
        item = format_article(article) + "\n\n"
        if chunk and len(chunk) + len(item) > MAX_MESSAGE_LEN:
            await reply_html(message, chunk)
            chunk = ""
        chunk += item
    if chunk:
        await reply_html(message, chunk)


async def do_search(update: Update, query: str) -> None:
    """Общая логика поиска"""
    query = query.strip()
    message = update.effective_message
    if not query:
        await message.reply_text("Введите запрос, например: /search космос")
        return
    if len(query) > MAX_QUERY_LEN:
        await message.reply_text("Слишком длинный запрос (максимум 300 символов).")
        return

    settings = storage.get_settings(update.effective_user.id)
    try:
        articles = await news_api.search_news(query, settings["count"])
    except news_api.NewsError as error:
        await message.reply_text(str(error))
        return
    await send_articles(update, articles, f"По запросу «{query}» ничего не найдено.")


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Приветствие и настройки по умолчанию"""
    storage.get_settings(update.effective_user.id)
    await update.effective_message.reply_text("Привет! Я бот новостей (данные из NewsAPI).\n\n" + HELP_TEXT)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Справка по командам"""
    await update.effective_message.reply_text(HELP_TEXT)


async def cmd_news(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Главные новости по настройкам пользователя"""
    settings = storage.get_settings(update.effective_user.id)
    try:
        articles = await news_api.get_top_headlines(settings["country"], settings["category"], settings["count"])
    except news_api.NewsError as error:
        await update.effective_message.reply_text(str(error))
        return
    await send_articles(update, articles, "По вашим настройкам новостей не нашлось. " 
                                          "Смените страну или категорию: /settings")


async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Поиск по аргументам команды search"""
    await do_search(update, " ".join(context.args))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Любое текстовое сообщение считаем поисковым запросом"""
    await do_search(update, update.effective_message.text)


async def cmd_settings(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Показать настройки и кнопки их изменения"""
    settings = storage.get_settings(update.effective_user.id)
    await update.effective_message.reply_text(settings_text(settings), reply_markup=settings_keyboard())


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Нажатие кнопки: сохранить настройку и обновить сообщение"""
    callback = update.callback_query
    key, value = callback.data.split(":")
    if key == "count":
        value = int(value)

    user_id = update.effective_user.id
    current = storage.get_settings(user_id)
    if current.get(key) == value:
        await callback.answer("Это значение уже выбрано.")
        return
    if not storage.set_setting(user_id, key, value):
        await callback.answer("Недопустимое значение.")
        return

    await callback.answer("Сохранено.")
    settings = storage.get_settings(user_id)
    await callback.edit_message_text(settings_text(settings), reply_markup=settings_keyboard())


async def cmd_unknown(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Ответ на неизвестную команду"""
    await update.effective_message.reply_text("Неизвестная команда. Список команд: /help")


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Глобальный обработчик"""
    logging.getLogger(__name__).error("Необработанная ошибка", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text("Произошла непредвиденная ошибка. Попробуйте позже.")
        except Exception:
            pass


def main() -> None:
    """Собрать приложение, включить обработчики и запустить бота."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if "ВСТАВЬТЕ" in BOT_TOKEN or "ВСТАВЬТЕ" in NEWS_API_KEY:
        raise SystemExit(
            "Заполните BOT_TOKEN и NEWS_API_KEY в config.py "
            "(шаблон — config_example.py)."
        )

    storage.init_db()
    application = Application.builder().token(BOT_TOKEN).build()

    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("help", cmd_help))
    application.add_handler(CommandHandler("news", cmd_news))
    application.add_handler(CommandHandler("search", cmd_search))
    application.add_handler(CommandHandler("settings", cmd_settings))
    application.add_handler(CallbackQueryHandler(on_button))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    application.add_handler(MessageHandler(filters.COMMAND, cmd_unknown))
    application.add_error_handler(on_error)

    application.run_polling()


if __name__ == "__main__":
    main()

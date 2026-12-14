"""Telegram-бот newsTGLab: новости и поиск через NewsAPI
Базовые команды продублированы кнопками

Категория при запасном варианте не фильтруется (домены дают просто свежие статьи изданий).
Это осознанный компромисс ради того, чтобы /news вообще чтo-тο показывал; для точной тематики есть /search.

Страны добавляются в трёх местах: storage.COUNTRIES, COUNTRY_LABELS в main.py и COUNTRY_DOMAINS в news_api.py.
"""

import logging
import sqlite3
from datetime import datetime
from html import escape
from telegram import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ReplyKeyboardMarkup,
    LinkPreviewOptions,
    Update)
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters)
from telegram.error import NetworkError, TelegramError, Conflict, InvalidToken
import news_api
import storage
from config import BOT_TOKEN, NEWS_API_KEY

# Ограничения под лимиты Telegram (4096 символов) и NewsAPI (q <= 500)
MAX_MESSAGE_LEN = 3500
MAX_DESC_LEN = 200
MAX_QUERY_LEN = 300
HELP_TEXT = (
    "Команды:\n"
    "/news — свежие новости по вашим настройкам\n"
    "/search <текст> — поиск, например: /search космос\n"
    "/settings — страна, категория и количество новостей\n"
    "/help — эта справка\n\n"
    "Можно пользоваться кнопками под полем ввода "
    "или просто отправить текст — бот поищет новости по нему."
)
COUNTRY_LABELS = {"ru": "Россия", "us": "США", "de": "Германия"}
CATEGORY_LABELS = {
    "general": "Общие",
    "technology": "Технологии",
    "sports": "Спорт",
    "business": "Бизнес",
    "science": "Наука",
}
# Надписи кнопок меню
# При нажатии приходят как обычные текстовые сообщения
BTN_NEWS = "📰 Свежие новости"
BTN_SEARCH = "🔍 Поиск новостей"
BTN_SETTINGS = "⚙️ Настройки"
BTN_HELP = "❓ Справка"


def main_keyboard() -> ReplyKeyboardMarkup:
    """Постоянная клавиатура с базовыми командами под полем ввода."""
    return ReplyKeyboardMarkup([[BTN_NEWS, BTN_SEARCH], [BTN_SETTINGS, BTN_HELP]], resize_keyboard=True,
                               input_field_placeholder="Команда или поисковый запрос…")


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
    """Отправить сообщение со ссылкой, предпросмотр ссылок отключен"""
    await message.reply_text(text, parse_mode="HTML", link_preview_options=LinkPreviewOptions(is_disabled=True))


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
    await send_articles(update, articles,
                        "Свежих новостей для этой страны сейчас нет даже в запасных источниках.\n"
                        "Попробуйте поиск: /search <тема> — он ищет по всему миру.")


async def cmd_search(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Поиск по аргументам команды search"""
    await do_search(update, " ".join(context.args))


async def cmd_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Вернуть кнопки меню, если клавиатура была скрыта."""
    await update.effective_message.reply_text("Главное меню:", reply_markup=main_keyboard())


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Кнопки меню и обычный текст"""
    text = update.effective_message.text.strip()
    if text == BTN_NEWS:
        await cmd_news(update, context)
    elif text == BTN_SEARCH:
        await update.effective_message.reply_text("Отправьте поисковый запрос текстом, например: космос")
    elif text == BTN_SETTINGS:
        await cmd_settings(update, context)
    elif text == BTN_HELP:
        await cmd_help(update, context)
    else:
        await do_search(update, text)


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
    logger = logging.getLogger(__name__)
    if isinstance(context.error, NetworkError):
        # Сюда попадают и таймауты Telegram
        logger.warning("Сетевая ошибка Telegram: %s", context.error)
        text = "Проблемы с сетью Telegram. Повторите запрос через минуту."
    else:
        logger.error("Необработанная ошибка", exc_info=context.error)
        text = "Произошла непредвиденная ошибка. Попробуйте позже."

    if isinstance(update, Update) and update.effective_message:
        try:
            await update.effective_message.reply_text(text)
        except TelegramError:
            pass  # сеть всё ещё недоступна


def main() -> None:
    """Собрать приложение, включить обработчики и запустить бота."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

    if "ВСТАВЬТЕ" in BOT_TOKEN or "ВСТАВЬТЕ" in NEWS_API_KEY:
        raise SystemExit("Заполните BOT_TOKEN и NEWS_API_KEY в config.py ")

    try:
        storage.init_db()
    except sqlite3.Error as error:
        raise SystemExit(f"Не удалось открыть базу настроек: {error}")

    application = Application.builder().token(BOT_TOKEN).build()

    # Включение обработчиков
    application.add_handler(CommandHandler("start", cmd_start))
    application.add_handler(CommandHandler("help", cmd_help))
    application.add_handler(CommandHandler("news", cmd_news))
    application.add_handler(CommandHandler("search", cmd_search))
    application.add_handler(CommandHandler("settings", cmd_settings))
    application.add_handler(CommandHandler("menu", cmd_menu))
    application.add_handler(CallbackQueryHandler(on_button))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    application.add_handler(MessageHandler(filters.COMMAND, cmd_unknown))
    application.add_error_handler(on_error)

    # add_error_handler ловит ошибки только при обработке сообщений
    # Сбой на старте происходит раньше и выбрасывается из run_polling - поэтому ловим его тут
    try:
        application.run_polling(bootstrap_retries=3)
    except InvalidToken:
        raise SystemExit("Telegram отклонил токен. Проверьте BOT_TOKEN в config.py.")
    except Conflict:
        raise SystemExit("Бот уже запущен в другом месте. Остановите второй экземпляр.")
    except NetworkError as error:
        raise SystemExit(
            "Нет связи с Telegram: истёк таймаут подключения.\n"
            "Включите VPN (или проверьте интернет) и запустите бота снова.\n"
            f"Техническая информация: {error}"
        )
    except TelegramError as error:
        raise SystemExit(f"Ошибка Telegram API: {error}")


if __name__ == "__main__":
    main()

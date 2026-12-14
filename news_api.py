"""Работа с NewsAPI (https://newsapi.org): новости и поиск.
Указан список запасных источников
"""

import httpx
from config import NEWS_API_KEY
import asyncio
import logging

BASE_URL = "https://newsapi.org/v2/"
TIMEOUT = 15.0      # секунд на запрос
MAX_ATTEMPTS = 2    # всего попыток при сетевом сбое
RETRY_DELAY = 1.0   # пауза между попытками, секунд
# Крупные издания стран: запасной источник, если top-headlines ничего не дал.
COUNTRY_DOMAINS = {
    "ru": "lenta.ru,rbc.ru,tass.ru,ria.ru",
    "us": "reuters.com,apnews.com,cnn.com",
    "de": "bild.de,spiegel.de,zeit.de"
}
LOGGER = logging.getLogger(__name__)


class NewsError(Exception):
    """Ошибка новостного сервиса с сообщением"""


def _explain_error(data: dict) -> str:
    """Перевести код ошибки NewsAPI в понятное сообщение"""
    code = data.get("code", "")
    if code in ("apiKeyInvalid", "apiKeyMissing", "apiKeyDisabled"):
        return "Проблема с ключом NewsAPI — проверьте config.py."
    if code in ("apiKeyExhausted", "rateLimited"):
        return "Исчерпан бесплатный лимит NewsAPI (100 запросов в день)."
    if code in ("parametersMissing", "parametersIncompatible"):
        return "Сервис отклонил параметры запроса. Измените настройки."
    return data.get("message") or "Неизвестная ошибка новостного сервиса."


def _network_message(error: Exception) -> str:
    """Подобрать понятное сообщение по типу сетевой ошибки"""
    if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.ProxyError)):
        return ("Не удалось подключиться к NewsAPI. Сервис может быть недоступен "
                "попробуйте использовать VPN.")
    if isinstance(error, httpx.TimeoutException):
        return "NewsAPI не ответил вовремя. Попробуйте ещё раз."
    return "Сетевая ошибка при обращении к NewsAPI. Попробуйте позже."


def _parse_response(response: httpx.Response, endpoint: str) -> list:
    """Проверить ответ NewsAPI и вернуть список статей"""
    # Все ради поимки всевозможных ошибок
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}

    if response.status_code == 429:
        raise NewsError("Исчерпан дневной лимит NewsAPI. Попробуйте завтра.")
    if response.status_code >= 500:
        raise NewsError("NewsAPI временно недоступен (ошибка сервера). Попробуйте позже.")
    if response.status_code != 200 or data.get("status") != "ok":
        raise NewsError(_explain_error(data))

    # Тут будет видно, что пусто именно на стороне API
    LOGGER.info("NewsAPI %s: totalResults=%s", endpoint, data.get("totalResults"))

    articles = data.get("articles") or []
    # Отбрасываем удалённые и неполные статьи
    return [
        a for a in articles
        if a.get("title") and a.get("url") and a["title"] != "[Removed]"
    ]


async def _request(endpoint: str, params: dict) -> list:
    """Запрос к NewsAPI; вернуть список статей или NewsError"""
    params["apiKey"] = NEWS_API_KEY
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as client:
                response = await client.get(BASE_URL + endpoint, params=params)
            return _parse_response(response, endpoint)
        except httpx.RequestError as error:
            # Сюда попадают обрыв связи, таймауты
            if attempt == MAX_ATTEMPTS:
                raise NewsError(_network_message(error)) from error
            await asyncio.sleep(RETRY_DELAY)

    raise NewsError("Не удалось получить ответ от NewsAPI.")


async def get_top_headlines(country: str, category: str, count: int) -> list:
    """Главные новости по стране и категории; при пустой выдаче - запасные варианты
    Покрытие top-headlines по странам кривое, поэтому пробуем:
    страна+категория -> только страна -> свежие статьи изданий этой страны
    """
    articles = await _request("top-headlines",
                              {"country": country, "category": category, "pageSize": count})
    if articles:
        return articles

    # Категория может сужать выдачу до нуля - пробуем без неё.
    articles = await _request("top-headlines", {"country": country, "pageSize": count})
    if articles:
        return articles

    # У top-headlines кривое покрытие многих стран - берём свежие статьи через everything
    domains = COUNTRY_DOMAINS.get(country)
    if domains:
        articles = await _request("everything",
                                  {"domains": domains, "sortBy": "publishedAt", "pageSize": count})
    return articles


async def search_news(query: str, count: int) -> list:
    """Поиск новостей по ключевым словам, сначала самые новые"""
    return await _request("everything", {"q": query, "sortBy": "publishedAt", "pageSize": count})

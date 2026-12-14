import httpx
from config import NEWS_API_KEY

BASE_URL = "https://newsapi.org/v2/"
TIMEOUT = 15.0


class NewsError(Exception):
    """Ошибка новостного сервиса с сообщением"""


def _explain_error(data: dict) -> str:
    code = data.get("code", "")
    if code in ("apiKeyInvalid", "apiKeyMissing", "apiKeyDisabled"):
        return "Проблема с ключом NewsAPI — проверьте config.py."
    if code in ("apiKeyExhausted", "rateLimited"):
        return "Исчерпан бесплатный лимит NewsAPI (100 запросов в день)."
    if code in ("parametersMissing", "parametersIncompatible"):
        return "Сервис отклонил параметры запроса. Измените настройки."
    return data.get("message") or "Неизвестная ошибка новостного сервиса."


async def _request(endpoint: str, params: dict) -> list:
    """Запрос к NewsAPI; вернуть список статей или NewsError"""
    params["apiKey"] = NEWS_API_KEY
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT) as client:
            response = await client.get(BASE_URL + endpoint, params=params)
    except httpx.RequestError:
        raise NewsError("Не удалось связаться с сервисом новостей. Попробуйте позже.")

    try:
        data = response.json()
    except ValueError:
        data = {}

    if response.status_code == 429:
        raise NewsError("Исчерпан дневной лимит NewsAPI. Попробуйте завтра.")
    if response.status_code != 200 or data.get("status") != "ok":
        raise NewsError(_explain_error(data))

    articles = data.get("articles") or []
    return [a for a in articles if a.get("title") and a.get("url") and a["title"] != "[Removed]"]


async def get_top_headlines(country: str, category: str, count: int) -> list:
    """Главные новости по стране и категории"""
    return await _request("top-headlines", {"country": country, "category": category, "pageSize": count})


async def search_news(query: str, count: int) -> list:
    """Поиск новостей по ключевым словам, сначала самые новые"""
    return await _request("everything", {"q": query, "sortBy": "publishedAt", "pageSize": count})

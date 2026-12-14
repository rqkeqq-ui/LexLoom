"""Открытый Steam Workshop API: названия и время обновления по ID.

Работает best-effort: без интернета приложение полностью функционально,
просто без воркшопных названий. Ключ API не требуется.
"""

from __future__ import annotations

from ck3loc.core import net

from dataclasses import dataclass

_API_URL = (
    "https://api.steampowered.com/ISteamRemoteStorage/"
    "GetPublishedFileDetails/v1/"
)


WORKSHOP_URL = "https://steamcommunity.com/sharedfiles/filedetails/?id={id}"


@dataclass
class WorkshopDetails:
    item_id: str
    title: str = ""
    time_updated: int = 0
    preview_url: str = ""
    result_ok: bool = False
    time_created: int = 0
    views: int | None = None
    subscriptions: int | None = None
    favorites: int | None = None
    visibility: int | None = None
    app_id: str = ""
    creator: str = ""


def workshop_page_url(mod_id: str) -> str:
    return WORKSHOP_URL.format(id=mod_id)


def fetch_details(item_ids: list[str], timeout: float = 10.0) -> dict[str, WorkshopDetails]:
    """Запросить детали для списка ID. Возвращает {} при любой сетевой ошибке."""
    if not item_ids:
        return {}
    try:
        import httpx
    except ImportError:
        return {}
    data = {"itemcount": str(len(item_ids))}
    for i, item in enumerate(item_ids):
        data[f"publishedfileids[{i}]"] = str(item)
    try:
        resp = net.post(_API_URL, data=data, timeout=timeout)
        resp.raise_for_status()
        payload = resp.json()
    except Exception:
        return {}
    out: dict[str, WorkshopDetails] = {}
    requested = set(map(str,item_ids))
    response = payload.get("response") if isinstance(payload,dict) else None
    if not isinstance(response,dict) or not isinstance(response.get("publishedfiledetails"),list):
        return {}
    for item in response["publishedfiledetails"]:
        if not isinstance(item,dict) or str(item.get("publishedfileid")) not in requested:
            continue
        item_id = str(item.get("publishedfileid", ""))
        ok = item.get("result") == 1
        def count(key):
            value = item.get(key)
            return int(value) if ok and str(value).isdecimal() else None
        out[item_id] = WorkshopDetails(
            item_id=item_id,
            title=item.get("title", "") if ok else "",
            time_updated=count('time_updated') or 0,
            app_id=str(item.get('consumer_app_id') or ''),
            creator=str(item.get('creator') or '') if ok else '',
            preview_url=item.get("preview_url", "") if ok else "",
            result_ok=ok,
            time_created=count('time_created') or 0, views=count('views'),
            subscriptions=count('subscriptions'), favorites=count('favorited'),
            visibility=count('visibility'),
        )
    return out

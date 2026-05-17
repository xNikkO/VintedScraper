from __future__ import annotations

import logging
import random
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

import requests
from vinted_scraper import VintedWrapper

logger = logging.getLogger(__name__)


@dataclass
class VintedItem:
    id: int
    title: str
    url: str
    price: str
    currency: str
    brand: str
    size: str
    seller: str
    seller_id: Optional[int]
    photo_url: str
    is_closed: bool = False
    is_for_sale: bool = True
    status_label: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)

    @property
    def is_sold(self) -> bool:
        if self.is_closed:
            return True
        if self.is_for_sale is False:
            return True
        if self.status_label and self.status_label.lower() in {
            "sold",
            "sprzedane",
            "closed",
            "zamkniete",
        }:
            return True
        return False

    @classmethod
    def from_api(cls, data: Dict[str, Any], base_url: str) -> "VintedItem":
        price_data = data.get("total_item_price") or data.get("price") or {}
        if isinstance(price_data, dict):
            amount = price_data.get("amount", "")
            currency = price_data.get("currency_code", "")
        else:
            amount = str(price_data)
            currency = data.get("currency", "")

        photo = ""
        photo_obj = data.get("photo") or {}
        if isinstance(photo_obj, dict):
            photo = photo_obj.get("url", "") or photo_obj.get("full_size_url", "")

        user = data.get("user") if isinstance(data.get("user"), dict) else {}
        path = data.get("path") or f"/items/{data.get('id')}"
        url = data.get("url") or f"{base_url}{path}"

        raw_seller_id = user.get("id") if user else None
        if raw_seller_id is None:
            raw_seller_id = data.get("user_id")
        try:
            seller_id: Optional[int] = (
                int(raw_seller_id) if raw_seller_id is not None else None
            )
        except (TypeError, ValueError):
            seller_id = None

        is_closed = bool(data.get("is_closed", False))
        is_for_sale = data.get("is_for_sale", True)
        if is_for_sale is None:
            is_for_sale = True

        status_label = ""
        for key in ("status", "item_status", "listing_status"):
            value = data.get(key)
            if isinstance(value, str) and value:
                status_label = value
                break

        return cls(
            id=int(data["id"]),
            title=str(data.get("title", "")),
            url=url,
            price=str(amount),
            currency=str(currency),
            brand=str(data.get("brand_title", "") or ""),
            size=str(data.get("size_title", "") or ""),
            seller=str(user.get("login", "") if user else ""),
            seller_id=seller_id,
            photo_url=photo,
            is_closed=is_closed,
            is_for_sale=bool(is_for_sale),
            status_label=status_label,
            raw=data,
        )


HTML_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


class VintedClient:
    _ITEM_LINK_RE = re.compile(r"/items/(\d+)(?:[\-/?\"'#]|$)")
    _STATUS_RE = re.compile(r"error code:\s*(\d+)")

    def __init__(self, domain: str = "vinted.pl", request_delay: float = 1.5) -> None:
        self.domain = domain
        self.base_url = f"https://www.{domain}"
        self.api_path = "/api/v2"
        self.request_delay = request_delay

        logger.info("Inicjalizacja VintedWrapper dla %s ...", self.base_url)
        self._wrapper = VintedWrapper(self.base_url)

        self._last_status_code: Optional[int] = None

        self._html_session = requests.Session()
        self._html_session.headers.update(
            {
                "User-Agent": HTML_USER_AGENT,
                "Accept-Language": "pl-PL,pl;q=0.9,en;q=0.8",
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;"
                    "q=0.9,image/avif,image/webp,*/*;q=0.8"
                ),
            }
        )

    def _api_get(
        self, endpoint: str, params: Optional[Dict[str, Any]] = None
    ) -> Optional[Dict[str, Any]]:
        if not endpoint.startswith("/"):
            endpoint = f"/{endpoint}"
        if not endpoint.startswith(self.api_path):
            endpoint = f"{self.api_path}{endpoint}"
        try:
            result = self._wrapper.curl(endpoint=endpoint, params=params or {})
            self._last_status_code = 200
            return result
        except RuntimeError as exc:
            match = self._STATUS_RE.search(str(exc))
            self._last_status_code = int(match.group(1)) if match else None
            logger.debug(
                "API GET %s -> RuntimeError (status=%s): %s",
                endpoint,
                self._last_status_code,
                exc,
            )
            return None
        except Exception as exc:
            self._last_status_code = None
            logger.debug(
                "API GET %s -> wyjatek %s: %s",
                endpoint,
                type(exc).__name__,
                exc,
            )
            return None

    def _sleep(self) -> None:
        time.sleep(self.request_delay + random.uniform(0, 0.6))

    def find_user_id(self, login: str) -> Optional[int]:
        data = self._api_get("/users", {"search_text": login, "per_page": 20, "page": 1})
        if not data:
            logger.warning("Wyszukiwanie uzytkownika '%s' nie powiodlo sie.", login)
            return None
        users = data.get("users") or []
        login_lower = login.lower()
        for user in users:
            if str(user.get("login", "")).lower() == login_lower:
                self._sleep()
                return int(user["id"])
        if users:
            logger.warning(
                "Brak dokladnego loginu '%s'. Najblizsi: %s",
                login,
                ", ".join(str(u.get("login", "")) for u in users[:5]),
            )
        else:
            logger.warning("Brak wynikow wyszukiwania uzytkownika '%s'.", login)
        self._sleep()
        return None

    def get_user(self, user_id: int) -> Optional[Dict[str, Any]]:
        data = self._api_get(f"/users/{user_id}")
        if not data:
            return None
        self._sleep()
        return data.get("user")

    def get_user_items(
        self,
        user_id: int,
        max_pages: int = 50,
        per_page: int = 96,
    ) -> List[VintedItem]:
        items = self._fetch_via_wardrobe(user_id, max_pages, per_page)
        if items:
            return items

        logger.warning(
            "Wardrobe API bez wynikow dla user_id=%s - probuje katalogu po loginie.",
            user_id,
        )
        items = self._fetch_via_catalog_search(user_id, max_pages, per_page)
        if items:
            return items

        logger.warning(
            "Katalog rowniez bez wynikow dla user_id=%s - probuje HTML profilu.",
            user_id,
        )
        return self._fetch_via_html_scraping(user_id, max_html_pages=10)

    def _fetch_via_wardrobe(
        self,
        user_id: int,
        max_pages: int,
        per_page: int,
    ) -> List[VintedItem]:
        collected: List[VintedItem] = []
        seen_ids: set[int] = set()

        for page in range(1, max_pages + 1):
            data = self._api_get(
                f"/wardrobe/{user_id}/items",
                {"page": page, "per_page": per_page, "order": "relevance"},
            )
            if data is None:
                logger.warning(
                    "wardrobe/%s/items - brak danych albo blad (page=%s).",
                    user_id,
                    page,
                )
                break

            items_raw = data.get("items") or []
            pagination = data.get("pagination") or {}

            if not items_raw:
                break

            page_count = 0
            for raw in items_raw:
                try:
                    item = VintedItem.from_api(raw, self.base_url)
                except Exception:
                    continue
                if item.seller_id is not None and int(item.seller_id) != int(user_id):
                    continue
                if item.id in seen_ids:
                    continue
                seen_ids.add(item.id)
                collected.append(item)
                page_count += 1

            total_pages = pagination.get("total_pages")
            total_entries = pagination.get("total_entries")
            logger.info(
                "wardrobe user_id=%s strona %s/%s -> %s przedmiotow (lacznie %s/%s)",
                user_id,
                pagination.get("current_page", page),
                total_pages or "?",
                page_count,
                len(collected),
                total_entries if total_entries is not None else "?",
            )

            self._sleep()
            if total_pages and page >= int(total_pages):
                break
            if len(items_raw) < per_page:
                break

        return collected

    def _fetch_via_catalog_search(
        self,
        user_id: int,
        max_pages: int,
        per_page: int,
    ) -> List[VintedItem]:
        login = self._login_for_user_id(user_id)
        if not login:
            logger.warning(
                "Brak loginu dla user_id=%s - nie mozna uzyc katalogu po loginie.",
                user_id,
            )
            return []

        collected: List[VintedItem] = []
        seen_ids: set[int] = set()

        for page in range(1, max_pages + 1):
            data = self._api_get(
                "/catalog/items",
                {
                    "search_text": login,
                    "page": page,
                    "per_page": per_page,
                    "order": "newest_first",
                },
            )
            if data is None:
                break
            items_raw = data.get("items") or []
            if not items_raw:
                break

            matched = 0
            mismatched = 0
            for raw in items_raw:
                try:
                    item = VintedItem.from_api(raw, self.base_url)
                except Exception:
                    continue
                if item.seller_id is None or int(item.seller_id) != int(user_id):
                    mismatched += 1
                    continue
                if item.id in seen_ids:
                    continue
                seen_ids.add(item.id)
                collected.append(item)
                matched += 1

            logger.info(
                "catalog search='%s' strona %s -> %s trafien, %s odrzuconych "
                "(lacznie %s)",
                login,
                page,
                matched,
                mismatched,
                len(collected),
            )
            self._sleep()
            if len(items_raw) < per_page:
                break

        return collected

    def _login_for_user_id(self, user_id: int) -> Optional[str]:
        info = self.get_user(user_id)
        if not info:
            return None
        login = info.get("login")
        return str(login) if login else None

    def _fetch_via_html_scraping(
        self,
        user_id: int,
        max_html_pages: int = 10,
    ) -> List[VintedItem]:
        candidate_ids = self._collect_item_ids_from_profile_html(user_id, max_html_pages)
        if not candidate_ids:
            return []

        logger.info(
            "html-scrape user_id=%s -> %s ID kandydatow do weryfikacji.",
            user_id,
            len(candidate_ids),
        )

        collected: List[VintedItem] = []
        for item_id in candidate_ids:
            data = self._api_get(f"/items/{item_id}/details")
            if data is None:
                continue
            payload = data.get("item") or {}
            if not payload:
                continue
            try:
                item = VintedItem.from_api(payload, self.base_url)
            except Exception:
                continue
            if item.seller_id is None or int(item.seller_id) != int(user_id):
                continue
            collected.append(item)
            time.sleep(self.request_delay * 0.5 + random.uniform(0, 0.4))

        logger.info(
            "html-scrape user_id=%s -> ostatecznie %s wlasnych ofert.",
            user_id,
            len(collected),
        )
        return collected

    def _collect_item_ids_from_profile_html(
        self,
        user_id: int,
        max_pages: int,
    ) -> List[int]:
        ordered_ids: List[int] = []
        seen: set[int] = set()

        for page in range(1, max_pages + 1):
            url = f"{self.base_url}/member/{user_id}"
            params = {"page": page} if page > 1 else None
            try:
                response = self._html_session.get(
                    url,
                    params=params,
                    headers={"Referer": f"{self.base_url}/"},
                    timeout=20,
                )
            except requests.RequestException as exc:
                logger.warning("Blad pobierania profilu %s: %s", user_id, exc)
                break

            if response.status_code != 200:
                logger.warning(
                    "Profil %s zwrocil %s (page=%s).",
                    user_id,
                    response.status_code,
                    page,
                )
                break

            page_ids = [int(m.group(1)) for m in self._ITEM_LINK_RE.finditer(response.text)]
            new_on_page = 0
            for iid in page_ids:
                if iid in seen:
                    continue
                seen.add(iid)
                ordered_ids.append(iid)
                new_on_page += 1

            logger.info(
                "html-scrape user_id=%s strona %s -> %s ID, %s nowych (lacznie %s)",
                user_id,
                page,
                len(page_ids),
                new_on_page,
                len(ordered_ids),
            )
            self._sleep()

            if new_on_page == 0:
                break

        return ordered_ids

    def get_item_status(self, item_id: int) -> Dict[str, Any]:
        data = self._api_get(f"/items/{item_id}/details")
        status = self._last_status_code

        if data is not None:
            payload = data.get("item") or {}
            if not payload:
                return {"exists": False, "is_sold": True, "blocked": False, "raw": None}
            is_closed = bool(payload.get("is_closed")) or bool(payload.get("is_hidden"))
            is_for_sale = payload.get("is_for_sale", True)
            is_sold = is_closed or (is_for_sale is False)
            time.sleep(self.request_delay * 0.5 + random.uniform(0, 0.4))
            return {
                "exists": True,
                "is_sold": is_sold,
                "blocked": False,
                "raw": payload,
            }

        if status in (404, 410):
            return {"exists": False, "is_sold": True, "blocked": False, "raw": None}

        return {"exists": False, "is_sold": False, "blocked": True, "raw": None}

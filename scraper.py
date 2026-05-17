from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

from config import Settings
from sheets_client import SheetsClient
from vinted_client import VintedClient, VintedItem

logger = logging.getLogger(__name__)


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _read_users_file(path: Path) -> List[str]:
    if not path.exists():
        raise FileNotFoundError(
            f"Brak pliku z lista uzytkownikow: {path}. "
            "Skopiuj users.txt.example do users.txt i wpisz sprzedawcow."
        )
    entries: List[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        entries.append(line)
    return entries


@dataclass
class UserResolution:
    raw: str
    login: str
    user_id: int


@dataclass
class ScrapeReport:
    users_total: int = 0
    users_resolved: int = 0
    users_failed: List[str] = field(default_factory=list)
    new_items: int = 0
    refreshed_items: int = 0
    confirmed_sold: int = 0
    disappeared_unknown: int = 0


def _tracked_row(item: VintedItem, login: str, user_id: int, now: str, status: str) -> List[str]:
    return [
        str(item.id),
        login,
        str(user_id),
        item.title,
        item.price,
        item.brand,
        item.url,
        now,
        now,
        status,
    ]


def _sold_row_from_item(
    item: VintedItem, login: str, user_id: int, first_seen: str, sold_at: str
) -> List[str]:
    return [
        str(item.id),
        login,
        str(user_id),
        item.title,
        item.price,
        item.brand,
        item.url,
        first_seen,
        sold_at,
    ]


def _sold_row_from_tracked(snapshot: Dict[str, str], sold_at: str) -> List[str]:
    return [
        snapshot.get("id", ""),
        snapshot.get("username", ""),
        snapshot.get("user_id", ""),
        snapshot.get("tytul", ""),
        snapshot.get("cena", ""),
        snapshot.get("marka", ""),
        snapshot.get("url", ""),
        snapshot.get("first_seen", ""),
        sold_at,
    ]


class UserCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._data: Dict[str, int] = {}
        if path.exists():
            try:
                self._data = {
                    str(k).lower(): int(v) for k, v in json.loads(path.read_text("utf-8")).items()
                }
            except (json.JSONDecodeError, ValueError):
                logger.warning("Niepoprawny cache %s - ignoruje.", path)
                self._data = {}

    def get(self, login: str) -> Optional[int]:
        return self._data.get(login.lower())

    def set(self, login: str, user_id: int) -> None:
        self._data[login.lower()] = int(user_id)
        self._flush()

    def _flush(self) -> None:
        self.path.write_text(json.dumps(self._data, indent=2, ensure_ascii=False), "utf-8")


class VintedSheetsScraper:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.vinted = VintedClient(
            domain=settings.vinted_domain,
            request_delay=settings.request_delay,
        )
        self.sheets = SheetsClient(
            sheet_id=settings.google_sheet_id,
            credentials_file=settings.google_credentials_file,
            tracked_worksheet=settings.tracked_worksheet,
            sold_worksheet=settings.sold_worksheet,
        )
        self.user_cache = UserCache(settings.user_id_cache_file)

    def _resolve_user(self, raw: str) -> Optional[UserResolution]:
        if raw.isdigit():
            user_id = int(raw)
            info = self.vinted.get_user(user_id)
            if not info:
                logger.error("Nie znaleziono profilu dla user_id=%s.", user_id)
                return None
            login = str(info.get("login", "")) or f"user_{user_id}"
            self.user_cache.set(login, user_id)
            return UserResolution(raw=raw, login=login, user_id=user_id)

        cached = self.user_cache.get(raw)
        if cached:
            logger.info("Cache: '%s' -> user_id=%s", raw, cached)
            return UserResolution(raw=raw, login=raw, user_id=cached)

        user_id = self.vinted.find_user_id(raw)
        if user_id is None:
            logger.error(
                "Nie udalo sie znalezc user_id dla '%s'. Wpisz numeryczne ID w users.txt.",
                raw,
            )
            return None
        self.user_cache.set(raw, user_id)
        return UserResolution(raw=raw, login=raw, user_id=user_id)

    def run(self) -> ScrapeReport:
        report = ScrapeReport()
        now = _now_iso()

        users_raw = _read_users_file(self.settings.users_file)
        report.users_total = len(users_raw)
        if not users_raw:
            logger.warning(
                "Plik %s nie zawiera zadnych uzytkownikow.",
                self.settings.users_file,
            )
            return report

        tracked = self.sheets.load_tracked()
        sold_ids = self.sheets.load_sold_ids()

        new_rows: List[List[str]] = []
        sold_rows: List[List[str]] = []
        status_updates: Dict[str, Dict[str, str]] = {}
        ids_seen_in_run: Set[str] = set()
        ids_per_user: Dict[int, Set[str]] = {}

        for raw in users_raw:
            resolution = self._resolve_user(raw)
            if not resolution:
                report.users_failed.append(raw)
                continue
            report.users_resolved += 1

            logger.info(
                "Sprawdzam wardrobe: '%s' (user_id=%s)",
                resolution.login,
                resolution.user_id,
            )
            try:
                items = self.vinted.get_user_items(
                    user_id=resolution.user_id,
                    max_pages=self.settings.max_pages_per_user,
                    per_page=self.settings.per_page,
                )
            except Exception as exc:
                logger.exception("Blad pobierania wardrobe '%s': %s", resolution.login, exc)
                report.users_failed.append(raw)
                continue

            if not items:
                logger.info(
                    "Brak przedmiotow dla '%s' (user_id=%s).",
                    resolution.login,
                    resolution.user_id,
                )
                continue

            user_seen: Set[str] = set()
            ids_per_user[resolution.user_id] = user_seen

            for item in items:
                sid = str(item.id)
                ids_seen_in_run.add(sid)
                user_seen.add(sid)

                snapshot = tracked.get(sid)
                if snapshot is None:
                    status = "sold" if item.is_sold else "active"
                    new_rows.append(
                        _tracked_row(item, resolution.login, resolution.user_id, now, status)
                    )
                    if item.is_sold and sid not in sold_ids:
                        sold_rows.append(
                            _sold_row_from_item(
                                item, resolution.login, resolution.user_id, now, now
                            )
                        )
                        sold_ids.add(sid)
                        report.confirmed_sold += 1
                    continue

                update: Dict[str, str] = {"last_seen": now}
                prev_status = snapshot.get("status", "active")
                new_status = "sold" if item.is_sold else "active"
                if prev_status != new_status:
                    update["status"] = new_status

                status_updates[sid] = update
                report.refreshed_items += 1

                if item.is_sold and sid not in sold_ids:
                    first_seen = snapshot.get("first_seen", now)
                    sold_rows.append(
                        _sold_row_from_item(
                            item, resolution.login, resolution.user_id, first_seen, now
                        )
                    )
                    sold_ids.add(sid)
                    report.confirmed_sold += 1

            time.sleep(self.settings.request_delay)

        candidates_to_verify = self._candidates_for_followup(
            tracked=tracked,
            sold_ids=sold_ids,
            ids_per_user=ids_per_user,
        )
        if candidates_to_verify:
            logger.info(
                "Wykryto %s ofert, ktore zniknely z wardrobe sprzedawcow - "
                "oznaczam jako sprzedane.",
                len(candidates_to_verify),
            )
            for sid, snapshot in candidates_to_verify:
                if sid in sold_ids:
                    continue
                sold_rows.append(_sold_row_from_tracked(snapshot, now))
                status_updates[sid] = {"status": "sold", "last_seen": now}
                sold_ids.add(sid)
                report.confirmed_sold += 1

        if new_rows:
            self.sheets.upsert_tracked(new_rows)
            report.new_items = len(new_rows)
        if sold_rows:
            self.sheets.append_sold(sold_rows)
        if status_updates:
            self.sheets.update_tracked_status(status_updates)

        return report

    def _candidates_for_followup(
        self,
        tracked: Dict[str, Dict[str, str]],
        sold_ids: Set[str],
        ids_per_user: Dict[int, Set[str]],
    ) -> List[Tuple[str, Dict[str, str]]]:
        candidates: List[Tuple[str, Dict[str, str]]] = []
        for sid, snapshot in tracked.items():
            if sid in sold_ids:
                continue
            if snapshot.get("status") != "active":
                continue
            try:
                user_id = int(snapshot.get("user_id", "") or 0)
            except ValueError:
                continue
            if user_id == 0 or user_id not in ids_per_user:
                continue
            if sid in ids_per_user[user_id]:
                continue
            candidates.append((sid, snapshot))
        return candidates

from __future__ import annotations

import logging
from pathlib import Path
from typing import Dict, Iterable, List, Set

import gspread
from google.oauth2.service_account import Credentials
from gspread.exceptions import WorksheetNotFound

logger = logging.getLogger(__name__)

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]

TRACKED_HEADERS = [
    "id",
    "username",
    "user_id",
    "tytul",
    "cena",
    "marka",
    "url",
    "first_seen",
    "last_seen",
    "status",
]

SOLD_HEADERS = [
    "id",
    "username",
    "user_id",
    "tytul",
    "cena",
    "marka",
    "url",
    "first_seen",
    "sold_at",
]


class SheetsClient:
    def __init__(
        self,
        sheet_id: str,
        credentials_file: Path,
        tracked_worksheet: str = "Tracked",
        sold_worksheet: str = "Sprzedane",
    ) -> None:
        if not Path(credentials_file).exists():
            raise FileNotFoundError(
                f"Brak pliku z poswiadczeniami: {credentials_file}."
            )
        creds = Credentials.from_service_account_file(str(credentials_file), scopes=SCOPES)
        self._gc = gspread.authorize(creds)
        self._sheet = self._gc.open_by_key(sheet_id)
        self._tracked = self._ensure_worksheet(tracked_worksheet, TRACKED_HEADERS)
        self._sold = self._ensure_worksheet(sold_worksheet, SOLD_HEADERS)

    def _ensure_worksheet(self, title: str, headers: List[str]) -> gspread.Worksheet:
        try:
            ws = self._sheet.worksheet(title)
        except WorksheetNotFound:
            ws = self._sheet.add_worksheet(title=title, rows=1000, cols=max(10, len(headers)))
            ws.append_row(headers, value_input_option="USER_ENTERED")
            return ws

        existing = ws.row_values(1)
        if existing != headers:
            data_rows = ws.get_all_values()[1:]
            if data_rows and existing and existing != headers:
                logger.warning(
                    "Naglowki w '%s' roznia sie od oczekiwanych (%s vs %s).",
                    title,
                    existing,
                    headers,
                )
            ws.update("A1", [headers])
        return ws

    def load_tracked(self) -> Dict[str, Dict[str, str]]:
        records = self._tracked.get_all_records()
        result: Dict[str, Dict[str, str]] = {}
        for row in records:
            item_id = str(row.get("id", "")).strip()
            if item_id:
                result[item_id] = {k: str(v) for k, v in row.items()}
        return result

    def upsert_tracked(self, rows: Iterable[List[str]]) -> None:
        rows_list = list(rows)
        if not rows_list:
            return
        self._tracked.append_rows(rows_list, value_input_option="USER_ENTERED")
        logger.info("Dopisano %s nowych przedmiotow do '%s'.", len(rows_list), self._tracked.title)

    def update_tracked_status(self, updates: Dict[str, Dict[str, str]]) -> None:
        if not updates:
            return
        records = self._tracked.get_all_values()
        if not records:
            return
        headers = records[0]
        try:
            id_col = headers.index("id")
            last_seen_col = headers.index("last_seen")
            status_col = headers.index("status")
        except ValueError:
            logger.warning("Niekompletne naglowki w zakladce Tracked - pomijam aktualizacje.")
            return

        batch = []
        for row_idx, row in enumerate(records[1:], start=2):
            if len(row) <= id_col:
                continue
            item_id = row[id_col].strip()
            update = updates.get(item_id)
            if not update:
                continue
            if "last_seen" in update:
                batch.append(
                    {
                        "range": gspread.utils.rowcol_to_a1(row_idx, last_seen_col + 1),
                        "values": [[update["last_seen"]]],
                    }
                )
            if "status" in update:
                batch.append(
                    {
                        "range": gspread.utils.rowcol_to_a1(row_idx, status_col + 1),
                        "values": [[update["status"]]],
                    }
                )
        if batch:
            self._tracked.batch_update(batch, value_input_option="USER_ENTERED")
            logger.info("Zaktualizowano %s pol w zakladce Tracked.", len(batch))

    def load_sold_ids(self) -> Set[str]:
        records = self._sold.get_all_records()
        return {str(r.get("id", "")).strip() for r in records if r.get("id")}

    def append_sold(self, rows: Iterable[List[str]]) -> None:
        rows_list = list(rows)
        if not rows_list:
            return
        self._sold.append_rows(rows_list, value_input_option="USER_ENTERED")
        logger.info("Dopisano %s sprzedanych przedmiotow do '%s'.", len(rows_list), self._sold.title)

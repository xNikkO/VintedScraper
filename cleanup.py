from __future__ import annotations

import logging

import gspread
from google.oauth2.service_account import Credentials

from config import settings
from sheets_client import SCOPES, SOLD_HEADERS, TRACKED_HEADERS


def _wipe(ws: gspread.Worksheet, headers: list) -> int:
    values = ws.get_all_values()
    rows_with_data = max(0, len(values) - 1)
    if rows_with_data == 0:
        return 0
    ws.clear()
    ws.append_row(headers, value_input_option="USER_ENTERED")
    return rows_with_data


def main() -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )
    log = logging.getLogger("cleanup")

    try:
        settings.validate()
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1

    creds = Credentials.from_service_account_file(
        str(settings.google_credentials_file), scopes=SCOPES
    )
    gc = gspread.authorize(creds)
    sheet = gc.open_by_key(settings.google_sheet_id)

    for title, headers in (
        (settings.tracked_worksheet, TRACKED_HEADERS),
        (settings.sold_worksheet, SOLD_HEADERS),
    ):
        try:
            ws = sheet.worksheet(title)
        except gspread.exceptions.WorksheetNotFound:
            log.info("Zakladka '%s' nie istnieje - pomijam.", title)
            continue
        cleared = _wipe(ws, headers)
        log.info("Zakladka '%s' - wyczyszczono %s wierszy.", title, cleared)

    log.info("Gotowe. Uruchom: python main.py -v")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

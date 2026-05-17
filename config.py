from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()


@dataclass
class Settings:
    google_sheet_id: str = os.getenv("GOOGLE_SHEET_ID", "")
    google_credentials_file: Path = Path(
        os.getenv("GOOGLE_CREDENTIALS_FILE", "credentials.json")
    )
    vinted_domain: str = os.getenv("VINTED_DOMAIN", "vinted.pl")
    users_file: Path = Path(os.getenv("USERS_FILE", "users.txt"))
    user_id_cache_file: Path = Path(
        os.getenv("USER_ID_CACHE_FILE", "user_id_cache.json")
    )
    max_pages_per_user: int = int(os.getenv("MAX_PAGES_PER_USER", "50"))
    per_page: int = int(os.getenv("PER_PAGE", "96"))
    request_delay: float = float(os.getenv("REQUEST_DELAY", "1.5"))
    tracked_worksheet: str = os.getenv("TRACKED_WORKSHEET", "Tracked")
    sold_worksheet: str = os.getenv("SOLD_WORKSHEET", "Sprzedane")

    @property
    def vinted_base_url(self) -> str:
        return f"https://www.{self.vinted_domain}"

    @property
    def vinted_api_url(self) -> str:
        return f"{self.vinted_base_url}/api/v2"

    def validate(self) -> None:
        if not self.google_sheet_id:
            raise RuntimeError(
                "Brak GOOGLE_SHEET_ID. Stworz plik .env (na podstawie .env.example) "
                "i wpisz ID swojego arkusza Google."
            )
        if not self.google_credentials_file.exists():
            raise RuntimeError(
                f"Brak pliku z poswiadczeniami Google: {self.google_credentials_file}. "
                "Pobierz JSON konta uslugowego z Google Cloud i zapisz go w katalogu projektu."
            )
        if not self.users_file.exists():
            raise RuntimeError(
                f"Brak pliku {self.users_file}. Skopiuj users.txt.example do users.txt "
                "i wpisz sprzedawcow do sledzenia."
            )


settings = Settings()

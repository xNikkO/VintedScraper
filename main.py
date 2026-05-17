from __future__ import annotations

import argparse
import logging
import sys

from config import settings
from scraper import VintedSheetsScraper


def setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Vinted seller tracker -> Google Sheets",
    )
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args()

    setup_logging(args.verbose)
    log = logging.getLogger("main")

    try:
        settings.validate()
    except RuntimeError as exc:
        log.error("%s", exc)
        return 1

    log.info("sheet_id:        %s", settings.google_sheet_id)
    log.info("domena Vinted:   %s", settings.vinted_domain)
    log.info("lista userow:    %s", settings.users_file)
    log.info("max stron/usera: %s", settings.max_pages_per_user)

    scraper = VintedSheetsScraper(settings)
    report = scraper.run()

    log.info("=== Raport ===")
    log.info("Uzytkownicy w pliku:        %s", report.users_total)
    log.info("Pomyslnie odpytanych:       %s", report.users_resolved)
    if report.users_failed:
        log.warning("Nieudane:                  %s", ", ".join(report.users_failed))
    log.info("Nowe przedmioty (Tracked):  %s", report.new_items)
    log.info("Odswiezone wpisy:           %s", report.refreshed_items)
    log.info("Potwierdzone sprzedane:     %s", report.confirmed_sold)
    log.info("Zniklo (nieokreslone):      %s", report.disappeared_unknown)
    return 0


if __name__ == "__main__":
    sys.exit(main())

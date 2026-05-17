# VintedScraper

Tracker konkretnych sprzedawców z Vinted, który zapisuje aktywne i sprzedane oferty do arkusza Google.

Skrypt cyklicznie sprawdza listę wybranych sprzedawców (po `user_id` lub loginie), pobiera ich aktualne ogłoszenia z Vinted i porównuje z poprzednim stanem zapisanym w arkuszu — wszystko, co zniknęło z profilu sprzedawcy między uruchomieniami, trafia do zakładki *Sprzedane*.

## Funkcje

- Pobieranie aktywnych ofert dla dowolnej liczby sprzedawców z Vinted (`vinted.pl`, `vinted.de`, `vinted.com`, …).
- Trzy strategie pobierania: `wardrobe API` → `catalog/items?search_text=login` → scraping HTML profilu (automatyczny fallback).
- Wykrywanie sprzedaży na podstawie zniknięć ofert między uruchomieniami.
- Zapis do Google Sheets (zakładki `Tracked` + `Sprzedane`).
- Cache'owanie mapowania `login → user_id` w lokalnym pliku JSON.
- Konfiguracja przez `.env` (nic wrażliwego w kodzie ani repo).
- Skrypt do czyszczenia arkusza (`cleanup.py`) na wypadek śmieci historycznych.

## Wymagania

- Python 3.10+
- Konto Google Cloud z możliwością utworzenia konta usługowego (Service Account)
- Arkusz Google, w którym ma się zapisywać dane

## Instalacja

```bash
git clone https://github.com/<twoj-uzytkownik>/VintedScraper.git
cd VintedScraper
python -m venv .venv

# Windows
.\.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
```

## Konfiguracja

### 1. Google Cloud — konto usługowe

1. Wejdź na <https://console.cloud.google.com/> i zaloguj się.
2. Utwórz nowy projekt (np. `vinted-scraper`).
3. **APIs & Services → Library** — włącz dwie usługi:
   - **Google Sheets API**
   - **Google Drive API**
4. **APIs & Services → Credentials → Create Credentials → Service account** — utwórz konto usługowe z dowolną nazwą.
5. Otwórz utworzone konto → **Keys → Add key → Create new key → JSON**. Pobierze się plik z poświadczeniami.
6. **Zmień nazwę** pobranego pliku na `credentials.json` i wrzuć do katalogu głównego projektu (obok `main.py`). Plik ten jest objęty `.gitignore` i nigdy nie powinien trafić do repo.
7. Otwórz plik `credentials.json`, skopiuj wartość pola `client_email`. Wygląda mniej więcej tak:
   ```
   nazwa-konta@nazwa-projektu.iam.gserviceaccount.com
   ```

### 2. Arkusz Google

1. Stwórz nowy arkusz Google (lub użyj istniejącego).
2. Wciśnij **Udostępnij**, wklej `client_email` z kroku poprzedniego, wybierz uprawnienie **Edytujący** i zapisz.
3. Z paska adresu skopiuj **ID arkusza** (część między `/d/` a `/edit`):
   ```
   https://docs.google.com/spreadsheets/d/<TUTAJ_TO_ID>/edit
   ```

### 3. Plik `.env`

Skopiuj `.env.example` jako `.env`:

```bash
# Windows (PowerShell)
Copy-Item .env.example .env

# macOS / Linux
cp .env.example .env
```

Otwórz `.env` i wpisz **swoje** wartości:

```
GOOGLE_SHEET_ID=tutaj_id_z_paska_adresu
GOOGLE_CREDENTIALS_FILE=credentials.json

VINTED_DOMAIN=vinted.pl

USERS_FILE=users.txt
USER_ID_CACHE_FILE=user_id_cache.json

MAX_PAGES_PER_USER=50
PER_PAGE=96
REQUEST_DELAY=1.5

TRACKED_WORKSHEET=Tracked
SOLD_WORKSHEET=Sprzedane
```

`.env` również znajduje się w `.gitignore`.

### 4. Lista sprzedawców `users.txt`

Skopiuj szablon:

```bash
# Windows (PowerShell)
Copy-Item users.txt.example users.txt

# macOS / Linux
cp users.txt.example users.txt
```

Otwórz `users.txt` i wpisz po jednej pozycji w linii — login lub numeryczne `user_id`. Linie zaczynające się od `#` oraz puste są ignorowane:

```
12345678
inny_login_sprzedawcy
```

**Skąd wziąć `user_id`?** Otwórz profil sprzedawcy w przeglądarce. URL ma postać:

```
https://www.vinted.pl/member/12345678-loginsprzedawcy
```

Liczba przed myślnikiem (`12345678`) to `user_id`. Jest pewniejsza niż sam login, bo wyszukiwarka Vinted bywa zawodna przy niestandardowych nickach.

`users.txt` jest w `.gitignore` — Twoja prywatna lista śledzonych sprzedawców nigdy nie trafi do repo.

## Uruchomienie

```bash
python main.py -v
```

Pierwsze uruchomienie zapisze wszystkie aktywne oferty do zakładki `Tracked`. Zakładka `Sprzedane` będzie pusta — Vinted publicznie nie udostępnia historii sprzedaży, więc detekcje pojawiają się dopiero od **drugiego uruchomienia**, gdy oferty zaczną znikać z profili sprzedawców.

### Czyszczenie arkusza

W razie potrzeby zerowania danych:

```bash
python cleanup.py
```

Skrypt wyczyści zakładki `Tracked` i `Sprzedane` (zachowując nagłówki).

## Automatyzacja

Aby skutecznie łapać sprzedaże, uruchamiaj skrypt cyklicznie (np. co 2–6 godzin).

### Windows — Harmonogram zadań

1. Otwórz **Harmonogram zadań → Utwórz zadanie podstawowe**.
2. Wyzwalacz: codziennie / co X godzin.
3. Akcja **Uruchom program**:
   - Program: `<sciezka-do-projektu>\.venv\Scripts\python.exe`
   - Argumenty: `main.py`
   - Rozpocznij w: `<sciezka-do-projektu>`

### Linux / macOS — `cron`

```cron
0 */4 * * * cd /sciezka/do/VintedScraper && .venv/bin/python main.py >> logs/scraper.log 2>&1
```

## Schemat zakładek w arkuszu

`Tracked` (śledzone aktywne oferty):

| id | username | user_id | tytul | cena | marka | url | first_seen | last_seen | status |
|----|----------|---------|-------|------|-------|-----|------------|-----------|--------|

`Sprzedane`:

| id | username | user_id | tytul | cena | marka | url | first_seen | sold_at |
|----|----------|---------|-------|------|-------|-----|------------|---------|

## Struktura projektu

```
VintedScraper/
├── main.py                # punkt wejścia (CLI)
├── cleanup.py             # zerowanie zakładek
├── scraper.py             # logika tracker → sprzedane
├── vinted_client.py       # klient Vinted (vinted-scraper + fallbacki)
├── sheets_client.py       # zapis do Google Sheets
├── config.py              # konfiguracja z .env
├── requirements.txt
├── .env.example           # szablon zmiennych środowiskowych
├── users.txt.example      # szablon listy sprzedawców
├── .gitignore
└── README.md
```

## Bezpieczeństwo

Pliki, **które NIGDY nie powinny trafić do publicznego repo** (i są chronione przez `.gitignore`):

| Plik | Co zawiera |
|------|------------|
| `credentials.json` | klucz prywatny konta usługowego Google |
| `.env` | ID arkusza, nazwy plików, parametry |
| `users.txt` | Twoja prywatna lista śledzonych sprzedawców |
| `user_id_cache.json` | cache mapowania login → user_id |

Przed pierwszym pushem do GitHuba sprawdź:

```bash
git status
```

i upewnij się, że żaden z powyższych plików nie jest na liście do commitu. Jeśli któryś jest — natychmiast popraw `.gitignore`.

## Ograniczenia

- **Nieoficjalne API.** Vinted może zmienić strukturę lub zaostrzyć blokady. Klient ma trzy strategie pobierania (wardrobe → katalog po loginie → HTML), więc jeśli jedna padnie, zwykle zadziała inna.
- **Sprzedane vs usunięte.** Vinted publicznie nie odróżnia oferty zakończonej zakupem od skasowanej przez sprzedającego. Każde zniknięcie z profilu jest traktowane jako sprzedaż — w praktyce ~99% przypadków to faktyczne sprzedaże, ale zakładkę `Sprzedane` należy traktować jako „bardzo prawdopodobnie sprzedane".
- **Pierwszy bieg = brak sprzedaży.** Detekcja działa wyłącznie przez porównanie z poprzednim stanem.
- **Tempo zapytań.** Domyślnie 1.5 s opóźnienia między requestami. Nie zmniejszaj tego poniżej ~1 s i nie wpisuj setek użytkowników, żeby nie zostać zablokowanym.

## Licencja

MIT — używaj na własną odpowiedzialność. Pamiętaj o regulaminie Vinted.

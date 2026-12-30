# Architektura bazy danych

Baza danych korzysta z SQLite i SQLAlchemy 2. Domyślny plik znajduje się w `data/sekretarka.sqlite3` względem katalogu głównego repozytorium. Moduł `backend.db.database` udostępnia `Base`, `DEFAULT_DB_PATH` oraz `create_db_engine(path: Path)`. Modele znajdują się w `backend.db.models`.

## Schemat

```mermaid
erDiagram
    documents ||--o{ chunks : zawiera
    conversations ||--o{ messages : obejmuje
    documents {
        INTEGER id PK
        TEXT filename
        TEXT file_path
        TEXT sha256 UK
        INTEGER page_count
        TEXT created_at
    }
    chunks {
        INTEGER id PK
        INTEGER document_id FK
        INTEGER page_number
        INTEGER chunk_index
        TEXT text
        BLOB embedding
    }
    conversations {
        INTEGER id PK
        TEXT title "NULL dozwolony"
        TEXT created_at
    }
    messages {
        INTEGER id PK
        INTEGER conversation_id FK
        INTEGER position
        TEXT role
        TEXT content
    }
    api_keys {
        INTEGER id PK
        TEXT provider
        TEXT name
        BLOB encrypted_key
    }
```

Funkcja `create_db_engine` włącza egzekwowanie kluczy obcych na swoich połączeniach SQLite. Przy bezpośrednim otwarciu pliku bazy należy włączyć je dla danego połączenia poleceniem `PRAGMA foreign_keys = ON`.

Unikalne są `documents.sha256`, para `(document_id, chunk_index)` w `chunks`, para `(conversation_id, position)` w `messages` oraz para `(provider, name)` w `api_keys`.

Pola `created_at` w `documents` i `conversations` domyślnie otrzymują datę UTC generowaną przez SQLite za pomocą `strftime`, w formacie ISO 8601 z dokładnością do sekund i sufiksem `Z`.

## Uruchomienie i testy

Testy wymagają Pythona 3.11 lub nowszego. Zostały sprawdzone z Pythonem 3.13.13 i SQLAlchemy 2.1.10.

Polecenia do wykonania testów:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.db.init_db
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

`backend.db.init_db.init_db(path: Path = DEFAULT_DB_PATH)` inicjalizuje brakujące tabele. Ponowne uruchomienie nie usuwa danych, ale `create_all` nie zmienia istniejących tabel ani nie wykonuje migracji.

## Publiczny interfejs CRUD

Funkcje importuje się z `backend.db.crud`. Dla każdej tabeli dostępne są `create_*`, `get_*`, `list_*`, `update_*` i `delete_*`. Dodatkowo `get_document_by_sha256(session, sha256)` wyszukuje dokument po skrócie.

Uwaga: Usunięcie dokumentu usuwa jego fragmenty i wektory, lecz nie plik PDF.

## Embeddingi

Modele o tym samym wymiarze mogą tworzyć nieporównywalne wektory. Przed zmianą modelu należy ponownie obliczyć embeddingi zapisanych fragmentów i używać zgodnego modelu do tworzenia embeddingów pytań.

Surowy BLOB nie zawiera nagłówka z identyfikatorem modelu ani długością wektora. Bez podania `expected_dimension` obcięcie danych o całe elementy może pozostać niewykryte.

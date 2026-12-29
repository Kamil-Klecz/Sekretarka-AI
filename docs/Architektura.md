# Architektura bazy danych

Baza danych korzysta z SQLite i SQLAlchemy 2. Domyślny plik znajduje się w `data/sekretarka.sqlite3` względem katalogu głównego repozytorium. Moduł `backend.db.database` udostępnia `Base`, `DEFAULT_DB_PATH` oraz `create_db_engine(path: Path)`. Modele `Document`, `Chunk`, `Conversation`, `Message` i `ApiKey` znajdują się w `backend.db.models`.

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

Wszystkie pola mają ograniczenie `NOT NULL`. Każde `id` jest kluczem głównym `INTEGER PRIMARY KEY AUTOINCREMENT`. `chunks.document_id` wskazuje na `documents.id`, a `messages.conversation_id` na `conversations.id`. Funkcja `create_db_engine` włącza egzekwowanie kluczy obcych na swoich połączeniach SQLite. Przy bezpośrednim otwarciu pliku bazy należy włączyć je dla danego połączenia poleceniem `PRAGMA foreign_keys = ON`.

Tabela `documents` przechowuje nazwę i ścieżkę pliku, skrót jego zawartości, liczbę stron oraz datę utworzenia rekordu. Każdy `chunk` zawiera identyfikator dokumentu, numer strony, indeks określający kolejność, tekst i jego wektor w polu `embedding`. Wiadomość zawiera identyfikator rozmowy, pozycję w historii, rolę i treść. Tabela `conversations` przechowuje datę utworzenia rozmowy.

Unikalne są `documents.sha256`, para `(document_id, chunk_index)` w `chunks`, para `(conversation_id, position)` w `messages` oraz para `(provider, name)` w `api_keys`. Baza nie ma ograniczeń `CHECK`.

Pola `created_at` w `documents` i `conversations` domyślnie otrzymują datę UTC generowaną przez SQLite za pomocą `strftime`, w formacie ISO 8601 z dokładnością do sekund i sufiksem `Z`.

W porównaniu ze schematem UML identyfikatory i klucze obce mają typ `INTEGER` zamiast `TEXT`. Dodano tabelę `api_keys` i opisane wyżej ograniczenia unikalności. Tabela `api_keys` przechowuje nazwę dostawcy, nazwę klucza i zaszyfrowaną wartość jako BLOB. Nie zawiera pola aktywności ani ograniczenia liczby aktywnych kluczy. Warstwa bazy nie implementuje szyfrowania ani zarządzania kluczem szyfrującym, który musi pozostać poza bazą. Sama tabela nie zapewnia szyfrowania zapisywanych danych.

## Uruchomienie i testy

Uruchom następujące polecenia w PowerShell z katalogu głównego repozytorium.

Testy wymagają Pythona 3.11 lub nowszego ze względu na `TestCase.enterContext`. Zostały sprawdzone z Pythonem 3.13.13 i SQLAlchemy 2.1.10.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.db.init_db
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```

`backend.db.init_db.init_db(path: Path = DEFAULT_DB_PATH)` inicjalizuje brakujące tabele. Ponowne uruchomienie nie usuwa danych, ale `create_all` nie zmienia istniejących tabel ani nie wykonuje migracji. Operacje CRUD i migracje nie są częścią tej warstwy.

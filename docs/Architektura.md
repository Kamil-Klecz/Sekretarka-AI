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

Wszystkie pola poza opcjonalnym `conversations.title` mają ograniczenie `NOT NULL`. Każde `id` jest kluczem głównym `INTEGER PRIMARY KEY AUTOINCREMENT`. `chunks.document_id` wskazuje na `documents.id`, a `messages.conversation_id` na `conversations.id`. Funkcja `create_db_engine` włącza egzekwowanie kluczy obcych na swoich połączeniach SQLite. Przy bezpośrednim otwarciu pliku bazy należy włączyć je dla danego połączenia poleceniem `PRAGMA foreign_keys = ON`.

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

`backend.db.init_db.init_db(path: Path = DEFAULT_DB_PATH)` inicjalizuje brakujące tabele. Ponowne uruchomienie nie usuwa danych, ale `create_all` nie zmienia istniejących tabel ani nie wykonuje migracji.

## Jednorazowe odtworzenie bazy DB-01

Starsza baza DB-01 nie ma `conversations.title`. Samo ponowne wywołanie `init_db()` nie doda tej kolumny. Zatrzymaj aplikacje korzystające z bazy i sprawdź liczbę rekordów we wszystkich pięciu tabelach. Na przykład w Pythonie otwórz istniejący plik SQLite i wykonaj `SELECT COUNT(*)` osobno dla `documents`, `chunks`, `conversations`, `messages` i `api_keys`. Uwzględnij także inne dane, które chcesz zachować. Nie usuwaj ani nie nadpisuj pliku zawierającego dane. Zachowaj go i utwórz nową bazę pod inną, nieistniejącą ścieżką, przekazując ją do `init_db(Path(...))`. Przenoszenie danych nie jest tu zaimplementowane.

Jeśli stara baza jest pusta, zachowaj ją przez zmianę nazwy, a następnie uruchom `python -m backend.db.init_db` z katalogu głównego projektu, aby utworzyć nową bazę pod domyślną ścieżką. Przed zmianą nazwy upewnij się, że nie istnieje plik docelowy i że wszystkie połączenia są zamknięte. Sprawdź nowy schemat przed ponownym uruchomieniem aplikacji. Jeśli używasz innej ścieżki, przekaż ją jawnie do `init_db`.

## Publiczny interfejs CRUD

Funkcje importuje się z `backend.db.crud`. Każda przyjmuje `Session` SQLAlchemy jako pierwszy argument. Dla każdej tabeli dostępne są `create_*`, `get_*`, `list_*`, `update_*` i `delete_*`. Dodatkowo `get_document_by_sha256(session, sha256)` wyszukuje dokument po skrócie. Argumenty pól tworzenia i aktualizacji są nazwane. Pełne sygnatury znajdują się w modułach pakietu.

- **Dokumenty.** `create_document(session, filename=..., file_path=..., sha256=..., page_count=...)`. Aktualizacja zmienia tylko nazwę i ścieżkę. Lista jest uporządkowana malejąco według ID. Skrót musi mieć 64 szesnastkowe znaki ASCII i jest normalizowany do małych liter.
- **Fragmenty.** `list_chunks(session, document_id)` sortuje po `chunk_index`. Zmiana tekstu wymaga przekazania nowego `embedding` w tym samym wywołaniu. Indeks jest stały po zapisie.
- **Rozmowy i wiadomości.** `create_conversation(session, title=None)` tworzy rozmowę bez tytułu, a `update_conversation(session, id, title=None)` go usuwa. Rozmowy są sortowane malejąco po ID, wiadomości danej rozmowy rosnąco po `position`. Pozycja nie podlega edycji.
- **Klucze.** `list_api_keys(session)` wybiera tylko `id`, `provider` i `name`, zwracając niemodyfikowalne `ApiKeyMetadata` w kolejności dostawcy i nazwy. `get_api_key(session, key_id)` zwraca pełny rekord. `encrypted_key` musi być gotowym szyfrogramem typu `bytes`. Szyfrowanie i zarządzanie kluczem należą do kodu wywołującego.

Kod wywołujący zarządza sesją i transakcją. Funkcje zapisujące wykonują `flush()`, ale nie zatwierdzają transakcji. Dzięki temu dokument i fragmenty można zapisać we wspólnym `with Session(engine) as session, session.begin():`. Wyjątki obsługuj poza blokiem `session.begin()`, aby transakcja została wycofana. Przy ręcznym zarządzaniu wywołaj `rollback()` po błędzie. Usunięcie dokumentu usuwa jego fragmenty i wektory, lecz nie plik PDF. Usunięcie rozmowy usuwa jej wiadomości. Oba usunięcia należą do transakcji wywołującego.

Odczyt pojedynczego brakującego rekordu zwraca `None`, a pusta lista `[]`. Usunięcie zwraca `True` lub `False`, edycja brakującego rekordu zgłasza `RecordNotFoundError`. Niepoprawne dane i brak pól do częściowej aktualizacji zgłaszają `ValueError`. Wymagane teksty nie mogą być puste ani zawierać wyłącznie białych znaków, dane binarne muszą być niepuste, numery stron i identyfikatory dodatnie, a indeksy i pozycje nieujemne. `DuplicateDocumentError` oznacza konflikt unikalnego SHA-256. Inne naruszenia ograniczeń zgłaszają `sqlalchemy.exc.IntegrityError`. Błąd blokady SQLite jest odrębny.

Moduł importu odpowiada za pliki, obliczenie SHA-256 i liczby stron oraz za granicę transakcji. Osoba 3 oblicza wektory. Serializacja i deserializacja wektorów należą do DB-03 osoby 4. CRUD obsługuje bajty, waliduje i przechowuje dane, nie oblicza skrótów ani wektorów i nie szyfruje kluczy.

## Przykład DB-02

Uruchom poniższy kod z katalogu głównego repozytorium z zainstalowanymi zależnościami. Korzysta wyłącznie z tymczasowej bazy, którą usuwa po zakończeniu.

```python
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from sqlalchemy.orm import Session

from backend.db.crud import (
    DuplicateDocumentError, create_document, get_document_by_sha256, list_documents,
)
from backend.db.database import create_db_engine
from backend.db.init_db import init_db

with TemporaryDirectory() as directory:
    path = Path(directory) / "example.sqlite3"
    init_db(path)
    engine = create_db_engine(path)
    try:
        digest = sha256(b"przykladowa zawartosc PDF").hexdigest()
        metadata = dict(filename="dokument.pdf", file_path="/pdf/dokument.pdf",
                        sha256=digest, page_count=3)
        with Session(engine) as session, session.begin():
            document = create_document(session, **metadata)
            print("Zapisano:", document.id, document.filename)
        with Session(engine) as session:
            found = get_document_by_sha256(session, digest)
            print("Znaleziono:", found.filename if found else None)
        try:
            with Session(engine) as session, session.begin():
                create_document(session, **{**metadata, "filename": "kopia.pdf"})
        except DuplicateDocumentError:
            print("Duplikat odrzucony")
        with Session(engine) as session:
            documents = list_documents(session)
            print("Lista:", [(d.filename, d.file_path, d.sha256, d.page_count)
                             for d in documents])
            assert len(documents) == 1 and documents[0].filename == "dokument.pdf"
    finally:
        engine.dispose()
```

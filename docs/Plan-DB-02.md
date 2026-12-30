# Funkcje CRUD i zadanie DB-02

Zespół potrzebuje wspólnego interfejsu do obsługi pięciu tabel z DB-01. Dzięki niemu moduł importu będzie mógł sprawdzić, czy plik jest już w bazie, a backend pobrać listę dokumentów.

## Zakres

- CRUD obejmuje `documents`, `chunks`, `conversations`, `messages` i `api_keys`.
- Rozmowa może mieć opcjonalny tytuł (`conversations.title`, typ `TEXT`). Można utworzyć ją bez tytułu, nadać go później, zmienić lub usunąć, zachowując identyfikator i datę utworzenia.
- DB-02 obejmuje zapis nazwy pliku, ścieżki, skrótu SHA-256 i liczby stron. SQLite uzupełnia datę utworzenia.
- Backend może pobrać listę dokumentów i znaleźć dokument po SHA-256. Unikalność skrótu wyklucza drugi zapis tej samej zawartości nawet pod inną nazwą.

## Sprawdzenie DB-02

W pustej bazie dodaj dokument, odszukaj go po skrócie i spróbuj ponownie zapisać ten sam plik. Drugi zapis powinien zostać odrzucony. Lista powinna zawierać tylko pierwszy wpis z poprawnymi metadanymi.

## Odtworzenie pustej bazy

Po dodaniu pola `title` do modelu odtworzymy pustą bazę z DB-01 bez migracji. Przed zastąpieniem pliku sprawdzimy, czy baza jest pusta. Jeśli zawiera dane, zachowamy plik i utworzymy nową bazę osobno. W dokumentacji opiszemy ten jednorazowy krok dla zespołu.

`init_db()` nadal tworzy tylko brakujące tabele. Test schematu dopuści `NULL` wyłącznie w polu `title`. Sprawdzimy również, czy ponowna inicjalizacja zachowuje zapisane rozmowy i tytuły.

## Obsługa duplikatów

Funkcja `create_document()` zgłasza `DuplicateDocumentError`, gdy dokument o podanym SHA-256 już istnieje. Jeśli dwa importy równocześnie sprawdzą ten sam skrót, oba mogą uznać plik za nowy. Przy zapisie rozstrzyga ograniczenie `UNIQUE` na `documents.sha256`. Testy sprawdzą, czy funkcja zgłasza ten wyjątek wyłącznie dla konfliktu skrótu i zachowuje pierwotne metadane.

## Edycja dokumentu

Funkcja `update_document()` pozwala zmienić wyłącznie `filename` i `file_path`. Zmiana zawartości PDF-u wymaga ponownego importu, ponieważ skrót, liczba stron, fragmenty i wektory opisują konkretną wersję pliku.

## Usuwanie powiązanych danych

- `delete_document()` usuwa dokument wraz z fragmentami i ich wektorami. Plik PDF pozostaje na dysku.
- `delete_conversation()` usuwa rozmowę wraz ze wszystkimi jej wiadomościami.

Każda operacja obejmuje jedną transakcję. Testy sprawdzą, czy wycofanie transakcji przywraca komplet danych oraz czy usunięcie dotyczy tylko wskazanego dokumentu lub rozmowy.

## Obsługa kluczy API

Za szyfrowanie i odszyfrowywanie odpowie osobny moduł w późniejszym etapie. Zgodnie z [architekturą bazy](Architektura.md) CRUD przyjmuje już zaszyfrowaną wartość jako `bytes` i przechowuje ją w polu `encrypted_key`. Za przekazanie szyfrogramu odpowiada kod wywołujący.

- `list_api_keys(session)` pobiera i zwraca wyłącznie `id`, `provider` i `name`.
- `get_api_key(session, key_id)` pobiera pełny rekord wraz z `encrypted_key`.

Test zapisze dwa klucze tego samego dostawcy pod różnymi nazwami. Sprawdzi dokładny zestaw pól każdego elementu listy oraz zgodność bajtów odczytanych po identyfikatorze z zapisaną wartością.

## Sesja i wspólna transakcja importu

Każda funkcja CRUD przyjmuje sesję SQLAlchemy jako pierwszy argument. Kod wywołujący zarządza czasem życia sesji oraz zatwierdzeniem i wycofaniem transakcji.

```python
with Session(engine) as session, session.begin():
    document = create_document(session, **metadata)
    for fragment in fragments:
        create_chunk(session, document_id=document.id, **fragment)
```

Moduł importu otwiera transakcję i przekazuje tę samą sesję SQLAlchemy do kolejnych funkcji CRUD. Po dodaniu dokumentu `session.flush()` pozwala uzyskać jego identyfikator potrzebny do zapisu fragmentów. Moduł importu zatwierdza całość po ostatnim zapisie. W razie błędu wycofuje wszystkie zmiany w bazie.

Test integracyjny powtórzy indeks pierwszego fragmentu przy zapisie drugiego. Oczekiwany wynik to `IntegrityError` i wycofanie całego importu. W nowej sesji sprawdzimy brak dokumentu i obu fragmentów.

## Zatwierdzony projekt techniczny

### Organizacja kodu

W pakiecie `backend/db/crud/` powstanie po jednym module na tabelę. Plik `__init__.py` udostępni publiczne funkcje, typ metadanych i wyjątki pod wspólną ścieżką `backend.db.crud`. W `errors.py` znajdą się wyjątki, a w `models.py` istniejącego pakietu `backend/db/` dodamy opcjonalny tytuł. Wystarczą obecne zależności projektu.

### Kontrakt funkcji

Pierwszy argument `session` ma typ `sqlalchemy.orm.Session`. Identyfikatory, numery stron, liczby stron, indeksy i pozycje mają typ `int`. Pola `embedding` i `encrypted_key` to `bytes`. Pozostałe wartości wejściowe to `str`. Gwiazdka oznacza argumenty przekazywane po nazwie. Poniższe sygnatury są skróconym zapisem interfejsu. Implementacja będzie zawierała pełne adnotacje typów.

#### Dokumenty — documents.py

```python
create_document(session, *, filename, file_path, sha256, page_count) -> Document
get_document(session, document_id) -> Document | None
get_document_by_sha256(session, sha256) -> Document | None
list_documents(session) -> list[Document]
update_document(session, document_id, *, filename=None, file_path=None) -> Document
delete_document(session, document_id) -> bool
```

Moduł importu podaje skrót obliczony z bajtów PDF-u i liczbę stron. CRUD sprawdza format skrótu (64 znaki szesnastkowe ASCII) i zamienia litery na małe przed zapisem oraz wyszukiwaniem. Zmiana nazwy lub ścieżki aktualizuje wyłącznie metadane. Lista dokumentów jest uporządkowana malejąco według `id`.

#### Fragmenty — chunks.py

```python
create_chunk(session, *, document_id, page_number, chunk_index, text, embedding) -> Chunk
get_chunk(session, chunk_id) -> Chunk | None
list_chunks(session, document_id) -> list[Chunk]
update_chunk(session, chunk_id, *, text=None, embedding=None, page_number=None) -> Chunk
delete_chunk(session, chunk_id) -> bool
```

Lista obejmuje jeden dokument w kolejności rosnącej według `chunk_index`. Zmiana tekstu wymaga przekazania odpowiadającego mu wektora w tym samym wywołaniu. Można samodzielnie poprawić numer strony lub odświeżyć wektor. Osoba 3 oblicza wektor. CRUD przyjmuje gotowe bajty. Konwersję między wektorem a bajtami dostarczy osoba 4 w ramach DB-03.

#### Rozmowy — conversations.py

```python
create_conversation(session, *, title=None) -> Conversation
get_conversation(session, conversation_id) -> Conversation | None
list_conversations(session) -> list[Conversation]
update_conversation(session, conversation_id, *, title: str | None) -> Conversation
delete_conversation(session, conversation_id) -> bool
```

Lista jest uporządkowana malejąco według `id`. Jawne przekazanie `title=None` usuwa tytuł.

#### Wiadomości — messages.py

```python
create_message(session, *, conversation_id, position, role, content) -> Message
get_message(session, message_id) -> Message | None
list_messages(session, conversation_id) -> list[Message]
update_message(session, message_id, *, content) -> Message
delete_message(session, message_id) -> bool
```

Lista obejmuje jedną rozmowę w kolejności rosnącej według `position`. Kod wywołujący przekazuje pozycję wiadomości i indeks fragmentu. Obie wartości są stałe po zapisie. Usunięcie rekordu może pozostawić lukę w numeracji.

#### Klucze API — api_keys.py

```python
create_api_key(session, *, provider, name, encrypted_key) -> ApiKey
get_api_key(session, key_id) -> ApiKey | None
list_api_keys(session) -> list[ApiKeyMetadata]
update_api_key(session, key_id, *, name=None, encrypted_key=None) -> ApiKey
delete_api_key(session, key_id) -> bool
```

`ApiKeyMetadata` to niemodyfikowalna klasa danych z polami `id`, `provider` i `name`. Zapytanie wybiera tylko te kolumny i sortuje po dostawcy oraz nazwie. Dostawca jest stały po zapisie. Dla jednego dostawcy można zapisać wiele kluczy o różnych nazwach. Wybór aktywnego klucza należy do aplikacji.

### Walidacja i wyniki

| Sytuacja | Wynik |
|---|---|
| Udane utworzenie lub edycja | Obiekt ORM po `flush()`, dostępny w sesji wywołującego |
| Brak wyniku przy odczycie | `None` dla jednego rekordu, `[]` dla listy |
| Edycja brakującego rekordu | `RecordNotFoundError` |
| Usunięcie | `True` po usunięciu, `False` dla brakującego ID |
| Błędne dane wejściowe lub brak pól do aktualizacji | `ValueError` |
| Powtórzony skrót dokumentu | `DuplicateDocumentError` |
| Pozostałe naruszenia unikalności lub kluczy obcych | `IntegrityError` SQLAlchemy |

Wymagane teksty muszą zawierać co najmniej jeden znak inny niż biały. Tekst fragmentu i treść wiadomości zachowują oryginalne formatowanie. Dane binarne muszą być niepuste. Liczba stron i numer strony są dodatnie, a indeks fragmentu i pozycja wiadomości zaczynają się od zera. W częściowych aktualizacjach `None` pomija pole, z wyjątkiem jawnego usuwania tytułu. Identyfikatory i daty utworzenia nadaje baza.

### Spójność zapisu

- Funkcje zapisujące wykonują `flush()`. Wyjątki należy obsługiwać poza blokiem `session.begin()`, aby w razie błędu SQLAlchemy wycofało całą transakcję. Przy ręcznym zarządzaniu sesją wywołujący odpowiada za `rollback()`. Zakres transakcji obejmuje bazę SQLite. Operacje na plikach należą do modułu importu.
- Przy tworzeniu dokumentu sprawdzimy kod `SQLITE_CONSTRAINT_UNIQUE` i wskazanie kolumny `documents.sha256` w źródłowym błędzie SQLite. Zachowamy pierwotny wyjątek jako przyczynę. Test z dwiema sesjami sprawdzi przypadek, gdy obie wyszukały skrót przed pierwszym zapisem, a druga próbuje zapisać go po zatwierdzeniu pierwszej. Błąd blokady bazy pozostaje odrębnym błędem.
- Przy usuwaniu dokumentu lub rozmowy CRUD najpierw wykona zbiorczy `DELETE` dla powiązanych rekordów, a potem usunie rodzica w tej samej sesji. Zachowamy obecne klucze obce SQLite i synchronizację wczytanych obiektów ORM. Operacja nie wymaga ładowania wektorów do pamięci.

### Kolejność wdrożenia i odbiór

1. **Schemat DB-01.** Dodać `title`, odtworzyć pustą bazę i zaktualizować `backend/tests/test_database.py`. Sprawdzić generowanie dat, opcjonalność tytułu oraz ponowną inicjalizację.
2. **Dokumenty i DB-02.** Wprowadzić wyjątki oraz funkcje dokumentów. W `backend/tests/test_documents.py` wykonać scenariusz DB-02, sprawdzić wielkość liter skrótu, edycję, brak rekordu i rozróżnianie błędów.
3. **Pozostałe tabele.** Równolegle przygotować fragmenty, rozmowy z wiadomościami i klucze API. W `backend/tests/` sprawdzić dla każdej grupy pełny cykl CRUD, kolejność list, walidację, konflikty i ograniczenia edycji. Sprawdzić osobno usuwanie tytułu, zmianę tekstu z wektorem i pola listy kluczy.
4. **Integracja.** Sprawdzić na tymczasowej bazie plikowej zatwierdzenie i wycofanie importu, oba przypadki usuwania zależności, izolację innych rekordów i ponowną próbę po błędzie. Odczytać wynik z nowej sesji.
5. **Dokumentacja i weryfikacja.** Uzupełnić [Architektura.md](Architektura.md) o schemat, publiczne importy, użycie sesji, wyjątki, odpowiedzialność modułów i przykład DB-02. Przeprowadzić przegląd kodu i uruchomić cały zestaw testów z katalogu głównego projektu.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s backend/tests -v
```


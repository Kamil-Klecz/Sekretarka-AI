
from pathlib import Path
from pypdf import PdfReader

# Sciezka do folderu z dokumentami PDF
BASE_DIR = Path(__file__).parent
PDF_DIR = BASE_DIR / "pdf"

# Wyszukiwanie wszystkich dokumentow PDF
pdf_files = sorted(PDF_DIR.rglob("*.pdf"))

print("SCIEZKA DO FOLDERU:", PDF_DIR.resolve())
print("LICZBA ZNALEZIONYCH PLIKOW:", len(pdf_files))

# Odczytywanie dokumentow
for pdf_path in pdf_files:

    print("\n" + "=" * 60)
    print("NAZWA PLIKU:", pdf_path.name)
    print("SCIEZKA:", pdf_path.resolve())

    try:
        reader = PdfReader(str(pdf_path))

        print("LICZBA STRON:", len(reader.pages))

        for number, page in enumerate(reader.pages, start=1):
            print(f"\n--- STRONA {number} ---")

            text = page.extract_text()
            print(text if text else "Brak tekstu na stronie.")

    except Exception as error:
        print("BLAD ODCZYTU:", error)

print("\nKONIEC ODCZYTYWANIA PDF")

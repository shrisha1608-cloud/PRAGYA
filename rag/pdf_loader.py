import pymupdf
from pathlib import Path


PDF_DIR = Path("data/pdfs")


def load_pdf(pdf_path):
    """
    Load a PDF page by page and preserve page numbers.
    """

    doc = pymupdf.open(pdf_path)

    pages = []

    for page_number, page in enumerate(doc, start=1):
        text = page.get_text("text").strip()

        pages.append({
            "source": pdf_path.name,
            "page": page_number,
            "text": text
        })

    doc.close()

    return pages


def main():
    print("=" * 60)
    print("PRAGYA PDF LOADER")
    print("=" * 60)

    pdf_files = list(PDF_DIR.glob("*.pdf"))

    if not pdf_files:
        print("\nNo PDF files found.")
        print(f"Put a PDF inside: {PDF_DIR}")
        return

    for pdf_path in pdf_files:

        print(f"\nSOURCE: {pdf_path.name}")
        print("=" * 60)

        pages = load_pdf(pdf_path)

        for item in pages:

            print(f"\nPAGE {item['page']}")
            print("-" * 40)

            text = item["text"]

            if text:
                print(text[:1000])
            else:
                print("[No extractable text]")

        print(f"\nTotal pages: {len(pages)}")


if __name__ == "__main__":
    main()
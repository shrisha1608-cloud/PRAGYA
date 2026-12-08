from pathlib import Path


DATA_DIR = Path("data/demo")


def load_documents():
    documents = []

    for file_path in DATA_DIR.glob("*"):
        if file_path.is_file():
            text = file_path.read_text(encoding="utf-8")

            documents.append({
                "source": file_path.name,
                "path": str(file_path),
                "text": text
            })

    return documents


if __name__ == "__main__":
    documents = load_documents()

    print(f"Loaded {len(documents)} documents\n")

    for document in documents:
        print("=" * 60)
        print(f"SOURCE: {document['source']}")
        print("=" * 60)
        print(document["text"][:300])
        print()
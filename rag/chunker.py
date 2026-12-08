def chunk_text(text, chunk_size=500, overlap=100):
    chunks = []

    start = 0

    while start < len(text):
        end = start + chunk_size

        chunk = text[start:end].strip()

        if chunk:
            chunks.append(chunk)

        start += chunk_size - overlap

    return chunks


if __name__ == "__main__":
    sample_text = (
        "Government policies contain important information. "
        "Different departments may store information separately. "
        "PRAGYA connects these sources to identify hidden issues."
    )

    chunks = chunk_text(sample_text, chunk_size=80, overlap=20)

    for i, chunk in enumerate(chunks):
        print(f"\nCHUNK {i + 1}")
        print("-" * 40)
        print(chunk)
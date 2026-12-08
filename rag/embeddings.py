"""
Embedding helpers.

Thin wrapper over rag.embedding_model so the model/client is created
once per process and all embedding calls are batched.
"""

from rag.embedding_model import (
    EMBEDDING_MODEL,
    embed_text,
    embed_texts,
    load_model,
)


MODEL = EMBEDDING_MODEL


def create_embedding(text):
    """Embed a single text using the shared, already-loaded model."""

    return embed_text(text).tolist()


def create_embeddings(texts, batch_size=None):
    """
    Create embeddings for multiple texts using batched requests.

    Returns:
        List of embedding vectors in the same order as `texts`.
    """

    if not texts:
        return []

    return embed_texts(texts, batch_size=batch_size).tolist()


if __name__ == "__main__":

    load_model(verbose=True)

    text = "Students arrive late because of irregular bus services."

    embedding = create_embedding(text)

    print("Embedding created successfully!")
    print(f"Vector dimensions: {len(embedding)}")
    print(f"First 10 values: {embedding[:10]}")

    texts = [
        "Students arrive late because of irregular bus services.",
        "Difficult terrain affects school attendance."
    ]

    embeddings = create_embeddings(texts)

    print("Batch embeddings created successfully!")
    print(f"Number of embeddings: {len(embeddings)}")
    print(f"Vector dimensions: {len(embeddings[0])}")

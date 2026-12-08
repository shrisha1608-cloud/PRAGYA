import numpy as np

from rag.vector_store import load_index
from rag.embeddings import create_embedding


def search(query, top_k=3):

    index, chunks = load_index()

    query_embedding = create_embedding(query)

    query_vector = np.array(
        [query_embedding],
        dtype="float32"
    )

    distances, indices = index.search(
        query_vector,
        top_k
    )

    results = []

    for distance, index_position in zip(
        distances[0],
        indices[0]
    ):

        result = chunks[index_position].copy()

        result["distance"] = float(distance)

        results.append(result)

    return results


if __name__ == "__main__":

    query = "What evidence connects transportation problems with education?"

    results = search(query, top_k=3)

    print("\nPRAGYA SEMANTIC SEARCH")
    print("=" * 60)

    for i, result in enumerate(results, start=1):

        print(f"\nRESULT {i}")
        print("-" * 60)

        print(f"Source: {result['source']}")
        print(f"Distance: {result['distance']:.4f}")
        print(f"Evidence:\n{result['text']}")
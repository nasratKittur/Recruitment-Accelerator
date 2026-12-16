"""Retrieve semantically similar candidates from ChromaDB."""

import numpy as np

from src.vector_database import candidate_collection


def retrieve_top_candidates(jd_embedding, top_k=100):

    if top_k <= 0:
        raise ValueError("top_k must be greater than zero.")

    total_candidates = candidate_collection.count()

    if total_candidates == 0:
        return []

    top_k = min(top_k, total_candidates)

    query_embedding = np.asarray(
        jd_embedding,
        dtype=np.float32,
    ).reshape(-1)

    if query_embedding.size == 0:
        raise ValueError("Job embedding cannot be empty.")

    results = candidate_collection.query(
        query_embeddings=[
            query_embedding.tolist()
        ],
        n_results=top_k,
        include=[
            "metadatas",
            "distances",
        ],
    )

    retrieved_candidates = []

    candidate_ids = results["ids"][0]
    distances = results["distances"][0]

    for candidate_id, distance in zip(
        candidate_ids,
        distances,
    ):

        similarity = 1.0 - float(distance)

        retrieved_candidates.append({
            "Candidate_ID": candidate_id,
            "Semantic_Similarity": similarity,
        })

    return retrieved_candidates
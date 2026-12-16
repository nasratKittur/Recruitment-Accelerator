import hashlib

import numpy as np

DEFAULT_MODEL = "all-MiniLM-L6-v2"

from functools import lru_cache

@lru_cache(maxsize=1)
def get_embedding_model(model_name=DEFAULT_MODEL):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(model_name)

def generate_content_hash(text):
    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


def store_candidate_embedding(
    candidate_id,
    profile_text,
    embedding,
    candidate_domain=None
):
    from src.vector_database import get_candidate_collection

    collection = get_candidate_collection()

    embedding = np.asarray(
        embedding,
        dtype=np.float32
    )

    content_hash = generate_content_hash(
        profile_text
    )

    collection.upsert(
        ids=[str(candidate_id)],

        embeddings=[
            embedding.tolist()
        ],

        metadatas=[{
            "candidate_id": str(candidate_id),
            "content_hash": content_hash,
            "model_name": "all-MiniLM-L6-v2",
            "candidate_domain": str(candidate_domain or "")
        }]
    )


def store_job_embedding(
    job_id,
    jd_text,
    embedding
):
    from src.vector_database import get_job_collection

    collection = get_job_collection()

    embedding = np.asarray(
        embedding,
        dtype=np.float32
    )

    content_hash = generate_content_hash(
        jd_text
    )

    collection.upsert(
        ids=[str(job_id)],

        embeddings=[
            embedding.tolist()
        ],

        metadatas=[{
            "job_id": str(job_id),
            "content_hash": content_hash,
            "model_name": "all-MiniLM-L6-v2"
        }]
    )

def cosine_similarity(left_embedding, right_embedding):
    """
    Calculate cosine similarity between two embeddings.
    """
    import numpy as np

    left = np.asarray(left_embedding, dtype=np.float32).reshape(-1)
    right = np.asarray(right_embedding, dtype=np.float32).reshape(-1)

    if left.shape != right.shape:
        raise ValueError(
            f"Embedding dimensions do not match: "
            f"{left.shape} != {right.shape}"
        )

    left_norm = np.linalg.norm(left)
    right_norm = np.linalg.norm(right)

    if left_norm == 0 or right_norm == 0:
        return 0.0

    similarity = np.dot(left, right) / (left_norm * right_norm)

    return float(similarity)

def embed_text(text, model=None):
    import numpy as np

    if not text or not text.strip():
        raise ValueError("Text cannot be empty.")

    model = model or get_embedding_model()

    embedding = model.encode(
        text,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False
    )

    return np.asarray(embedding, dtype=np.float32)
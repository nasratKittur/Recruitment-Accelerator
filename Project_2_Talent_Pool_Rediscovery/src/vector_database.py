"""Persistent ChromaDB storage for candidate and job embeddings."""

import hashlib
import os
from pathlib import Path

import numpy as np
import chromadb

from src.embedding_store import (
    embed_text,
    DEFAULT_MODEL,
)


PROJECT_ROOT = Path(__file__).resolve().parent.parent

CHROMA_PATH = Path(
    os.getenv(
        "CHROMA_PATH",
        str(PROJECT_ROOT / "chroma_db")
    )
).expanduser().resolve()


# --------------------------------------------------
# INITIALIZE CHROMADB
# --------------------------------------------------

CHROMA_PATH.mkdir(parents=True, exist_ok=True)

client = chromadb.PersistentClient(
    path=str(CHROMA_PATH)
)


# --------------------------------------------------
# COLLECTIONS
# --------------------------------------------------

candidate_collection = client.get_or_create_collection(
    name="candidate_profiles",
    metadata={"hnsw:space": "cosine"}
)

job_collection = client.get_or_create_collection(
    name="job_descriptions",
    metadata={"hnsw:space": "cosine"}
)


# --------------------------------------------------
# CONTENT HASH
# --------------------------------------------------

def generate_content_hash(text):

    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


# --------------------------------------------------
# GET EXISTING EMBEDDING
# --------------------------------------------------

def get_existing_embedding(
    collection,
    record_id,
    content_hash
):

    result = collection.get(
        ids=[str(record_id)],
        include=[
            "embeddings",
            "metadatas"
        ]
    )

    if not result["ids"]:
        return None

    metadata = result["metadatas"][0]

    if metadata.get("content_hash") != content_hash:
        return None

    if metadata.get("model_name") != DEFAULT_MODEL:
        return None

    embedding = result["embeddings"][0]

    if embedding is None:
        return None

    return np.asarray(
        embedding,
        dtype=np.float32
    )


# --------------------------------------------------
# STORE OR RETRIEVE EMBEDDING
# --------------------------------------------------

def get_or_create_embedding(
    collection,
    record_id,
    text,
    record_type
):

    if not record_id:
        raise ValueError(
            f"{record_type} ID cannot be empty."
        )

    if not text or not text.strip():
        raise ValueError(
            f"{record_type} text cannot be empty."
        )

    record_id = str(record_id)

    content_hash = generate_content_hash(text)

    # Check whether an unchanged vector already exists.
    cached_embedding = get_existing_embedding(
        collection,
        record_id,
        content_hash
    )

    if cached_embedding is not None:

        print(
            f"Using cached {record_type} embedding: "
            f"{record_id}"
        )

        return cached_embedding

    # Generate a new embedding.
    embedding = embed_text(text)

    # Store or update the vector.
    collection.upsert(
        ids=[record_id],

        embeddings=[
            embedding.tolist()
        ],

        metadatas=[{
            "record_id": record_id,
            "record_type": record_type,
            "content_hash": content_hash,
            "model_name": DEFAULT_MODEL
        }]
    )

    print(
        f"New/updated {record_type} embedding: "
        f"{record_id}"
    )

    embedding = np.asarray(
        embedding,
        dtype=np.float32,
    )

    if embedding.ndim != 1 or embedding.size == 0:
        raise ValueError(
            f"Invalid embedding generated for {record_type}: {record_id}"
        )

    return embedding

# --------------------------------------------------
# CANDIDATE EMBEDDING
# --------------------------------------------------

def get_candidate_embedding(
    candidate_id,
    profile_text
):

    return get_or_create_embedding(
        collection=candidate_collection,
        record_id=candidate_id,
        text=profile_text,
        record_type="candidate"
    )


# --------------------------------------------------
# JOB EMBEDDING
# --------------------------------------------------

def get_job_embedding(
    job_id,
    jd_text
):

    return get_or_create_embedding(
        collection=job_collection,
        record_id=job_id,
        text=jd_text,
        record_type="job"
    )


# --------------------------------------------------
# DATABASE SUMMARY
# --------------------------------------------------

def get_vector_database_summary():

    return {
        "candidate_vectors": candidate_collection.count(),
        "job_vectors": job_collection.count(),
        "storage_path": str(CHROMA_PATH)
    }
import chromadb

# Connect to your existing local database
client = chromadb.PersistentClient(
    path="./chroma_db"
)

# List all collections
collections = client.list_collections()

print("\n========== CHROMADB COLLECTIONS ==========")

for col in collections:
    collection = client.get_collection(col.name)

    print("\nCollection:", col.name)
    print("Total records:", collection.count())

    # Retrieve first 5 records
    records = collection.get(
        limit=5,
        include=[
            "documents",
            "metadatas",
            "embeddings"
        ]
    )

    for i, record_id in enumerate(records["ids"]):
        print("\nRecord ID:", record_id)
        print("Document:", records["documents"][i])
        print("Metadata:", records["metadatas"][i])

        embedding = records["embeddings"][i]

        print("Embedding dimension:", len(embedding))
        print("First 5 vector values:", embedding[:5])

print("\n========== INSPECTION COMPLETED ==========")

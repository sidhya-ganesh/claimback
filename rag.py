import chromadb
from chunk import chunk_text, clean_text

client = chromadb.PersistentClient(path="chroma_db")
# client.delete_collection("usps_rules") ran just once
collection = client.get_or_create_collection(
    "usps_rules", metadata={"hnsw:space": "cosine"})

def build_index(chunks):
    existing = collection.get()["ids"]
    # delete any existing chunks
    if existing:
        collection.delete(ids=existing)
    # give each chunk an id like "chunk-0", "chunk-1", ...
    ids = [f"chunk-{i}" for i in range(len(chunks))]
    # add them with collection.upsert(ids=..., documents=...)
    collection.upsert(ids=ids, documents=chunks)

def retrieve(query, n_results=3):
    # use collection.query(query_texts=[query], n_results=n_results,
    #                      include=["documents", "distances"])
    results = collection.query(query_texts=[query], n_results=n_results,
                               include=["documents", "distances"])
    # return a list of {"text": ..., "distance": ...}
    return [{"text": doc, "distance": dist} for doc, dist in zip(results["documents"][0], results["distances"][0])]

if __name__ == "__main__":
    with open("data/ups_claims.txt") as f:
        chunks = chunk_text(clean_text(f.read()))
    build_index(chunks)
    print("stored:", collection.count())

    for q in ["How long do I have to file a damage claim?",
              "What proof of value do I need?",
              "Can I appeal a denied claim?"]:
        print("\nQ:", q)
        for r in retrieve(q):
            print(f"  {r['distance']:.3f}  {r['text'][:200]!r}")
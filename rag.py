import chromadb
from chunk import chunk_text, clean_text
import os
from dotenv import load_dotenv
from groq import Groq 
MODEL = "openai/gpt-oss-20b"
FALLBACK = "I couldn't find that in the USPS claim rules I have."

load_dotenv()
llm = Groq(api_key=os.getenv("GROQ_API_KEY"))

SYSTEM_PROMPT = f"""You answer questions about USPS claim rules.
Answer ONLY from the rules provided below. Do not use outside knowledge.
After each fact, cite its section number in brackets, like [1.4].
Always use [ ] square brackets, never any other bracket style!
If the answer is not in the rules, say exactly: {FALLBACK}"""

def answer(question):
    results = retrieve(question)
    context = "\n---\n".join(r["text"] for r in results)

    response = llm.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": f"Rules:\n{context}\n\nQuestion: {question}"},
        ],
        temperature=0,  # deterministic output so eval scores only change when the code does
    )

    reply = response.choices[0].message.content
    # the model sometimes cites with 【】 despite the prompt; normalize to []
    return reply.replace("【", "[").replace("】", "]")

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

RULES_FILE = "data/ups_claims.txt"


def ensure_index():
    """A fresh server has no rules index (chroma_db/ isn't in git), so build it once at startup."""
    if collection.count() == 0:
        with open(RULES_FILE) as f:
            build_index(chunk_text(clean_text(f.read())))
    return collection.count()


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
              "Can I appeal a denied claim?",
              "Does FedEx refund late packages?"]:
        print("\nQ:", q)
        print("A:", answer(q))
        for r in retrieve(q):
            print(f"  {r['distance']:.3f}  {r['text'][:200]!r}")

    for i, c in enumerate(chunks):
        if "3.2 Proof of Value" in c or "credit card statement" in c:
            print(i, "-----\n", c)
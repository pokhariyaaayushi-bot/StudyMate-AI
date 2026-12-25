import os
import chromadb
from sentence_transformers import SentenceTransformer

from chunker import extract_text_from_pdf, create_chunks

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# 1. Load the embedding model (runs locally)
model = SentenceTransformer("all-MiniLM-L6-v2")

# 2. Create a persistent vector database (saved in the ./chroma_db folder)
client = chromadb.PersistentClient(path=os.path.join(BASE_DIR, "chroma_db"))
collection = client.get_or_create_collection(
    name="documents",
    metadata={"hnsw:space": "cosine"},   # use cosine similarity
)


def index_pdf(pdf_path, doc_name):
    pages = extract_text_from_pdf(pdf_path)
    chunks = create_chunks(pages)

    if not chunks:
        print(f"No extractable text found in {doc_name}")
        return 0

    texts = [c["text"] for c in chunks]
    embeddings = model.encode(texts, show_progress_bar=True).tolist()

    collection.delete(where={"doc": doc_name})   # remove old version of this doc
    collection.upsert(
        ids=[f"{doc_name}-{c['id']}" for c in chunks],
        documents=texts,
        embeddings=embeddings,
        metadatas=[{"doc": doc_name, "page": c["page"]} for c in chunks],
    )
    print(f"Indexed {len(chunks)} chunks from {doc_name}")
    return len(chunks)


def search(question, top_k=3):
    count = collection.count()
    if count == 0:
        print("Database is empty. Index a PDF first.")
        return

    query_embedding = model.encode([question]).tolist()
    results = collection.query(
        query_embeddings=query_embedding,
        n_results=min(top_k, count),
    )

    documents = results["documents"]
    metadatas = results["metadatas"]
    distances = results["distances"]
    if not documents or not metadatas or not distances:
        return

    for text, meta, dist in zip(
        documents[0],
        metadatas[0],
        distances[0],
    ):
        print(f"\n[{meta['doc']} | page {meta['page']} | distance {dist:.3f}]")
        print(text)


if __name__ == "__main__":
    pdf_path = input("PDF path (or press Enter to skip indexing): ").strip().strip('"')
    if pdf_path:
        index_pdf(pdf_path, doc_name=os.path.basename(pdf_path))

    while True:
        q = input("\nAsk a question (or type 'exit'): ").strip()
        if not q:
            continue
        if q.lower() == "exit":
            break
        search(q)
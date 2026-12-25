import os
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"), override=True)   # override=True so .env beats any old environment value

from google import genai
from google.genai import types

from index_and_search import model, collection   # embedding model + vector DB

# ---------- Config ----------
LLM_MODEL = "gemini-3.5-flash-lite"   # if "not found", check AI Studio for the current free model name
MAX_DISTANCE = 0.6               # in-document ~0.33-0.40, out-of-document ~0.67+ in your tests
TOP_K = 4

SYSTEM_PROMPT = (
    "You are a study assistant. Answer the question using ONLY the provided "
    "sources. After each fact, cite the source like [doc, p.3]. "
    "If the sources do not contain the answer, say exactly: "
    "\"I couldn't find this in the uploaded documents.\" "
    "Do not use outside knowledge."
)

NOT_FOUND = "I couldn't find this in the uploaded documents."

api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
if not api_key:
    raise SystemExit("GEMINI_API_KEY not found. Add it to your .env file.")

client = genai.Client(api_key=api_key)


# ---------- Retrieval ----------
def retrieve(question, top_k=TOP_K, doc_filter=None):
    count = collection.count()
    if count == 0:
        return []

    query_embedding = model.encode([question]).tolist()
    if doc_filter:
        results = collection.query(
            query_embeddings=query_embedding,
            n_results=min(top_k, count),
            where={"doc": doc_filter},
        )
    else:
        results = collection.query(
            query_embeddings=query_embedding,
            n_results=min(top_k, count),
        )

    documents = results["documents"]
    metadatas = results["metadatas"]
    distances = results["distances"]
    if not documents or not metadatas or not distances:
        return []

    hits = []
    for text, meta, dist in zip(
        documents[0],
        metadatas[0],
        distances[0],
    ):
        page = meta["page"]
        hits.append({
            "text": text,
            "doc": str(meta["doc"]),
            "page": page if isinstance(page, int) else 0,
            "distance": float(dist),
        })
    return hits


def build_user_message(question, hits):
    sources = "\n\n".join(
        f"[Source {i}: {h['doc']}, p.{h['page']}]\n{h['text']}"
        for i, h in enumerate(hits, start=1)
    )
    return f"Sources:\n{sources}\n\nQuestion: {question}"


# ---------- LLM layer (swap this function to change provider) ----------
def call_llm(user_message):
    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=user_message,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            max_output_tokens=1000,
            temperature=0.2,          # low = more factual, less creative
        ),
    )
    return response.text or NOT_FOUND


# ---------- Main RAG function ----------
def answer(question, doc_filter=None):
    hits = retrieve(question, doc_filter=doc_filter)
    relevant = [h for h in hits if h["distance"] <= MAX_DISTANCE]

    # No close match: skip the LLM call (saves quota, avoids hallucination)
    if not relevant:
        return NOT_FOUND, []

    try:
        text = call_llm(build_user_message(question, relevant))
    except Exception as e:
        return f"LLM error: {e}", relevant

    return text, relevant


def run_text_action(action, selected_text, doc_name=None, page=None):
    instructions = {
        "explain": (
            "Explain the following passage clearly and simply for a student. "
            "Break down any key terms or concepts using ONLY the passage."
        ),
        "summarise": (
            "Summarise the following passage in concise bullet points. "
            "Capture only the key points from the passage."
        ),
        "rewrite": (
            "Rewrite the following passage in clearer, easier-to-read study notes "
            "without adding outside information."
        ),
    }
    task = instructions.get(action)
    if not task:
        raise ValueError(f"Unsupported action: {action}")

    source_label = ""
    if doc_name and page:
        source_label = f" (from {doc_name}, p.{page})"
    elif doc_name:
        source_label = f" (from {doc_name})"

    prompt = f"{task}\n\nPassage{source_label}:\n\"\"\"\n{selected_text}\n\"\"\""
    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=(
                "You are StudyMate AI, a helpful study assistant. "
                "Work strictly from the passage provided by the user."
            ),
            max_output_tokens=1000,
            temperature=0.3,
        ),
    )
    return response.text or "No response generated."


# ---------- Terminal chat ----------
if __name__ == "__main__":
    print("StudyMate AI ready. Type 'exit' to quit.")
    while True:
        q = input("\nAsk a question (or 'exit'): ").strip()
        if not q:
            continue
        if q.lower() == "exit":
            break

        text, sources = answer(q)
        print("\n" + text)

        if sources:
            print("\nSources used:")
            for s in sources:
                print(f"  - {s['doc']}, page {s['page']} (distance {s['distance']:.2f})")